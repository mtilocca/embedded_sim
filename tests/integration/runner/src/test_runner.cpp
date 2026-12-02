// core/rt/runner scheduling the registered simulations plus two probe sims on
// native_sim. Time there is simulated, so periods and overruns are exact.
#include "core/registry.h"
#include "core/rt/runner.h"
#include "core/rt/stats.h"
#include "core/simulation.h"
#include "net/telemetry.h"

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>
#include <cerrno>
#include <cmath>
#include <cstring>

namespace bus = net::telemetry;

namespace {

constexpr int kRunMs = 4000;
constexpr int kMaxTicks = 512;

class Probe : public sim::Simulation {
public:
	Probe(const char *name, uint32_t period, int prio, uint32_t busy_us)
		: name_(name), period_(period), prio_(prio), busy_us_(busy_us)
	{
	}
	const char *name() const override { return name_; }
	int init() override { return 0; }
	uint32_t period_ms() const override { return period_; }
	int priority() const override { return prio_; }
	void step(const rt::Tick &t) override
	{
		if (count < kMaxTicks) {
			ticks[count++] = t;
		}
		if (busy_us_) {
			k_busy_wait(busy_us_);
		}
	}
	rt::Tick ticks[kMaxTicks];
	int count = 0;

private:
	const char *name_;
	uint32_t period_;
	int prio_;
	uint32_t busy_us_;
};

Probe fast("fast", 20, 3, 0);
Probe hog("hog", 50, 12, 70000); // every step takes longer than its period

sim::Simulation *all[CONFIG_SIM_MAX_TASKS];
size_t n_enabled, n_all;
int start_result, too_many_result;

struct Reading {
	float value;
	uint32_t uptime_ms;
	char unit[12];
};
Reading temps[32];
int n_temps;

int capture(const bus::Message &m)
{
	if (strcmp(m.sim, "sensors") == 0 && strcmp(m.signal, "demo_temp") == 0 &&
	    n_temps < (int)ARRAY_SIZE(temps)) {
		Reading &r = temps[n_temps++];
		r.value = m.sample.value;
		r.uptime_ms = m.sample.uptime_ms;
		strncpy(r.unit, m.unit, sizeof(r.unit));
	}
	return 0;
}

// rt::start() can only be called once, so the whole run happens here.
void *setup()
{
	zassert_ok(bus::add_sink(capture));
	sim::Simulation *const *list = sim::enabled(n_enabled);
	for (size_t i = 0; i < n_enabled; i++) {
		all[n_all++] = list[i];
	}
	all[n_all++] = &fast;
	all[n_all++] = &hog;

	too_many_result = rt::start(all, CONFIG_SIM_MAX_TASKS + 1); // rejected up front
	for (size_t i = 0; i < n_all; i++) {
		zassert_ok(all[i]->init());
	}
	start_result = rt::start(all, n_all);
	k_msleep(kRunMs + 5);
	return nullptr;
}

rt::Stats stats_of(const char *want, uint32_t *period_out = nullptr)
{
	const char *name;
	uint32_t period;
	rt::Stats st;
	for (size_t i = 0; rt::get_task(i, name, period, st); i++) {
		if (strcmp(name, want) == 0) {
			if (period_out) {
				*period_out = period;
			}
			return st;
		}
	}
	zassert_unreachable("no task %s", want);
	return {};
}

} // namespace

ZTEST(runner, test_registry_lists_enabled_sims_in_order)
{
	const char *want[] = {"sensors", "scada", "robotics", "pumps"};
	zassert_equal(n_enabled, ARRAY_SIZE(want));
	for (size_t i = 0; i < n_enabled; i++) {
		zassert_str_equal(all[i]->name(), want[i]);
	}
}

ZTEST(runner, test_start_limits)
{
	zassert_equal(too_many_result, -ENOMEM);
	zassert_ok(start_result);
	const char *name;
	uint32_t period;
	rt::Stats st;
	zassert_false(rt::get_task(n_all, name, period, st));
}

ZTEST(runner, test_each_sim_runs_at_its_period)
{
	for (size_t i = 0; i < n_enabled; i++) {
		uint32_t period;
		const rt::Stats st = stats_of(all[i]->name(), &period);
		zassert_equal(period, all[i]->period_ms());
		zassert_within(st.runs, kRunMs / period, 1, "%s ran %u times", all[i]->name(),
			       st.runs);
		zassert_equal(st.overruns, 0, "%s overran", all[i]->name());
	}
}

ZTEST(runner, test_ticks_are_drift_free_and_numbered)
{
	zassert_within(fast.count, kRunMs / 20, 1);
	for (int i = 1; i < fast.count; i++) {
		zassert_equal(fast.ticks[i].seq, static_cast<uint32_t>(i));
		zassert_equal(fast.ticks[i].dt_us, 20000);
		zassert_within(fast.ticks[i].now_us - fast.ticks[0].now_us, i * 20000ULL, 1000ULL,
			       "tick %d drifted", i);
	}
}

ZTEST(runner, test_a_busy_low_priority_sim_does_not_disturb_a_high_priority_one)
{
	const rt::Stats st = stats_of("fast");
	zassert_equal(st.overruns, 0);
	zassert_true(st.max_jitter_us < 1000, "jitter %u us", st.max_jitter_us);
}

ZTEST(runner, test_overruns_are_counted_and_missed_deadlines_skipped)
{
	const rt::Stats st = stats_of("hog");
	// 70 ms of work every 50 ms: each run overruns and the next starts on the
	// following 100 ms boundary instead of queueing up.
	zassert_within(st.runs, kRunMs / 100, 2, "runs %u", st.runs);
	zassert_within(st.overruns, st.runs, 1, "overruns %u of %u", st.overruns, st.runs);
	zassert_true(st.max_exec_us >= 70000);
	for (int i = 1; i < hog.count; i++) {
		const uint64_t gap = hog.ticks[i].now_us - hog.ticks[i - 1].now_us;
		zassert_within(gap, 100000ULL, 1000ULL, "gap %llu us", (unsigned long long)gap);
	}
}

ZTEST(runner, test_sensor_sim_publishes_on_the_bus_at_2_hz)
{
	zassert_within(n_temps, kRunMs / 500, 1, "%d samples", n_temps);
	for (int i = 0; i < n_temps; i++) {
		zassert_str_equal(temps[i].unit, "degC");
		// 20 degC +/- 5 with a 60 s period
		const float t = temps[i].uptime_ms * 1e-3f;
		const float want = 20.0f + 5.0f * sinf(2.0f * 3.14159265f * t / 60.0f);
		zassert_within(temps[i].value, want, 0.05f, "at %u ms", temps[i].uptime_ms);
		if (i) {
			zassert_within(temps[i].uptime_ms - temps[i - 1].uptime_ms, 500, 2);
		}
	}
}

ZTEST_SUITE(runner, NULL, setup, NULL, NULL, NULL);
