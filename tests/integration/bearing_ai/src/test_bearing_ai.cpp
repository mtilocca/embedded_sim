// bearing_ai sim + TensorFlow Lite Micro + telemetry bus, captured by a test sink.
// step() is driven with synthetic ticks, so the run is deterministic and covers
// the whole condition schedule and every replay window.
#include "core/simulation.h"
#include "net/telemetry.h"
#include "gen/model_data.h"
#include "gen/window_bank.h"

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>
#include <cmath>
#include <cstring>

namespace sim {
Simulation &bearing_ai();
}

namespace bus = net::telemetry;
using namespace bearing_model;

namespace {

constexpr int kPublishEvery = 5;
constexpr int kPhaseSteps = CONFIG_SIM_BEARING_AI_DWELL_S * 1000 / 100;
constexpr int kSchedule[] = {0, 1, 0, 2, 0, 3};
constexpr int kPhases = ARRAY_SIZE(kSchedule);
constexpr int kSteps = kPhases * kPhaseSteps;
constexpr int kSamples = kSteps / kPublishEvery;

enum Signal {
	P_NORMAL,
	P_INNER,
	P_BALL,
	P_OUTER,
	ANOMALY,
	PREDICTED,
	TRUTH,
	INFER_US,
	VIB_RMS,
	SIGNALS
};

const char *const kNames[SIGNALS] = {"p_normal", "p_inner",         "p_ball",
				     "p_outer",  "anomaly_score",   "predicted_class",
				     "true_class", "infer_us",      "vib_rms"};
const char *const kUnits[SIGNALS] = {"prob",  "prob",  "prob", "prob", "prob",
				     "class", "class", "us",   "g"};

struct Sample {
	uint32_t seq;
	float v[SIGNALS];
	int seen[SIGNALS];
};

Sample samples[kSamples];
int n_samples;
Sample *current; // sample being filled by the sink, nullptr = none expected
int unexpected;
int init_result;

int capture(const bus::Message &m)
{
	if (current == nullptr || strcmp(m.sim, "bearing_ai") != 0) {
		unexpected++;
		return 0;
	}
	for (int i = 0; i < SIGNALS; i++) {
		if (strcmp(m.signal, kNames[i]) == 0 && strcmp(m.unit, kUnits[i]) == 0) {
			current->v[i] = m.sample.value;
			current->seen[i]++;
			return 0;
		}
	}
	unexpected++;
	return 0;
}

// Run the whole schedule once; the tests below inspect what came out of the bus.
void *setup()
{
	zassert_ok(bus::add_sink(capture));
	sim::Simulation &s = sim::bearing_ai();
	init_result = s.init();
	if (init_result != 0) {
		return nullptr;
	}
	for (int seq = 0; seq < kSteps; seq++) {
		current = nullptr;
		if (seq % kPublishEvery == 0) {
			current = &samples[n_samples++];
			current->seq = seq;
		}
		s.step(rt::Tick{static_cast<uint64_t>(seq) * 100000u, 100000u,
				static_cast<uint32_t>(seq)});
	}
	current = nullptr;
	return nullptr;
}

void before(void *)
{
	zassert_equal(init_result, 0, "bearing_ai init failed");
}

int truth_of(const Sample &s)
{
	return kSchedule[(s.seq / kPhaseSteps) % kPhases];
}

const int16_t *window_of(const Sample &s)
{
	return kBank[truth_of(s) * kBankPerClass + (s.seq % kBankPerClass)];
}

} // namespace

ZTEST(bearing_ai, test_identity)
{
	sim::Simulation &s = sim::bearing_ai();
	zassert_str_equal(s.name(), "bearing_ai");
	zassert_equal(s.period_ms(), 100);
}

ZTEST(bearing_ai, test_publishes_all_signals_every_fifth_step_only)
{
	zassert_equal(n_samples, kSamples);
	zassert_equal(unexpected, 0, "%d unknown or off-beat messages", unexpected);
	for (int k = 0; k < n_samples; k++) {
		for (int i = 0; i < SIGNALS; i++) {
			zassert_equal(samples[k].seen[i], 1, "seq %u signal %s seen %d times",
				      samples[k].seq, kNames[i], samples[k].seen[i]);
		}
	}
}

ZTEST(bearing_ai, test_schedule_is_reported_as_ground_truth)
{
	for (int k = 0; k < n_samples; k++) {
		zassert_equal((int)samples[k].v[TRUTH], truth_of(samples[k]), "seq %u",
			      samples[k].seq);
	}
}

ZTEST(bearing_ai, test_outputs_are_consistent)
{
	for (int k = 0; k < n_samples; k++) {
		const float *v = samples[k].v;
		float sum = 0;
		int best = 0;
		for (int c = 0; c < kClasses; c++) {
			zassert_between_inclusive(v[P_NORMAL + c], 0.0f, 1.0f);
			sum += v[P_NORMAL + c];
			best = v[P_NORMAL + c] > v[P_NORMAL + best] ? c : best;
		}
		zassert_within(sum, 1.0f, 1e-4f);
		zassert_equal((int)v[PREDICTED], best);
		zassert_within(v[ANOMALY], 1.0f - v[P_NORMAL], 1e-6f);
		zassert_true(v[INFER_US] >= 0.0f);
	}
}

ZTEST(bearing_ai, test_vibration_rms_matches_the_replayed_window)
{
	for (int k = 0; k < n_samples; k++) {
		const int16_t *w = window_of(samples[k]);
		double mean = 0, var = 0;
		for (int i = 0; i < kWindow; i++) {
			mean += w[i];
		}
		mean /= kWindow;
		for (int i = 0; i < kWindow; i++) {
			const double d = w[i] - mean;
			var += d * d;
		}
		const float want =
			static_cast<float>(sqrt(var / kWindow) / static_cast<double>(kLsbPerG));
		zassert_within(samples[k].v[VIB_RMS], want, 1e-4f * want, "seq %u",
			       samples[k].seq);
	}
}

ZTEST(bearing_ai, test_every_replay_window_is_exercised)
{
	bool used[kBankWindows] = {};
	for (int k = 0; k < n_samples; k++) {
		used[(window_of(samples[k]) - &kBank[0][0]) / kWindow] = true;
	}
	for (int i = 0; i < kBankWindows; i++) {
		zassert_true(used[i], "window %d never replayed", i);
	}
}

// The windows come from the motor load held out of training. The int8 model gets
// 30 of the 32 bank windows right (the two misses are inner race -> ball, its
// known weakness); normal-vs-fault is perfect.
ZTEST(bearing_ai, test_anomaly_detection_is_perfect_on_the_replay_bank)
{
	for (int k = 0; k < n_samples; k++) {
		const bool faulty = truth_of(samples[k]) != 0;
		zassert_equal(samples[k].v[ANOMALY] > 0.5f, faulty, "seq %u score %f",
			      samples[k].seq, (double)samples[k].v[ANOMALY]);
	}
}

ZTEST(bearing_ai, test_fault_classification_accuracy)
{
	int total[kClasses] = {}, correct[kClasses] = {};
	for (int k = 0; k < n_samples; k++) {
		const int t = truth_of(samples[k]);
		total[t]++;
		correct[t] += (int)samples[k].v[PREDICTED] == t;
	}
	int all = 0;
	for (int c = 0; c < kClasses; c++) {
		TC_PRINT("class %s: %d/%d correct\n", kClassNames[c], correct[c], total[c]);
		all += correct[c];
	}
	TC_PRINT("overall: %d/%d\n", all, n_samples);
	zassert_equal(correct[0], total[0], "false alarms on healthy windows");
	zassert_true(correct[1] * 8 >= total[1] * 5, "inner race recall below 5/8");
	zassert_equal(correct[2], total[2], "ball");
	zassert_true(correct[3] * 8 >= total[3] * 7, "outer race recall below 7/8");
	zassert_true(all * 100 >= n_samples * 90, "overall accuracy below 90 %%");
}

ZTEST_SUITE(bearing_ai, NULL, setup, before, NULL, NULL);
