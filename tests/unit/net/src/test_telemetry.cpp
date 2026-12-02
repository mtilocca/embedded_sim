// Telemetry bus: fan-out to sinks, owned copies, drop reporting.
#include "net/telemetry.h"

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>
#include <cerrno>
#include <cstring>

namespace bus = net::telemetry;
using net::mqtt::Quality;

namespace {

bus::Message got_a, got_b;
int count_a, count_b;
int result_b;
int fifth_sink_result;

int sink_a(const bus::Message &m)
{
	got_a = m;
	count_a++;
	return 0;
}

int sink_b(const bus::Message &m)
{
	got_b = m;
	count_b++;
	return result_b;
}

int sink_null(const bus::Message &)
{
	return 0;
}

// Sinks cannot be removed, so the whole table is filled once per test binary.
void *setup()
{
	zassert_ok(bus::add_sink(sink_b)); // first, so its failure precedes sink_a
	zassert_ok(bus::add_sink(sink_a));
	zassert_ok(bus::add_sink(sink_null));
	zassert_ok(bus::add_sink(sink_null));
	fifth_sink_result = bus::add_sink(sink_null);
	return nullptr;
}

void before(void *)
{
	count_a = count_b = 0;
	result_b = 0;
}

} // namespace

ZTEST(telemetry, test_sink_table_is_bounded)
{
	zassert_equal(fifth_sink_result, -ENOMEM);
}

ZTEST(telemetry, test_every_sink_gets_the_sample)
{
	zassert_ok(bus::publish("pumps", "pressure", {2.5f, "bar", Quality::Uncertain, 42}));
	zassert_equal(count_a, 1);
	zassert_equal(count_b, 1);
	zassert_str_equal(got_a.sim, "pumps");
	zassert_str_equal(got_a.signal, "pressure");
	const auto s = got_a.view();
	zassert_equal(s.value, 2.5f);
	zassert_str_equal(s.unit, "bar");
	zassert_true(s.quality == Quality::Uncertain);
	zassert_equal(s.uptime_ms, 42);
}

ZTEST(telemetry, test_a_dropping_sink_is_reported_but_does_not_starve_others)
{
	result_b = -ENOMEM;
	zassert_equal(bus::publish("a", "b", {1.0f}), -ENOMEM);
	zassert_equal(count_a, 1);
}

ZTEST(telemetry, test_strings_are_copied_not_referenced)
{
	char sim[] = "sim", signal[] = "sig", unit[] = "degC";
	zassert_ok(bus::publish(sim, signal, {1.0f, unit}));
	sim[0] = signal[0] = unit[0] = 'X';
	zassert_str_equal(got_a.sim, "sim");
	zassert_str_equal(got_a.signal, "sig");
	zassert_str_equal(got_a.view().unit, "degC");
	zassert_is_null(got_a.sample.unit, "dangling pointer must not be kept");
}

ZTEST(telemetry, test_long_names_are_truncated_and_terminated)
{
	zassert_ok(bus::publish("abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrstuvwxyz0123",
				{1.0f, "abcdefghijklmnopqrstuvwxyz"}));
	zassert_equal(strlen(got_a.sim), sizeof(got_a.sim) - 1);
	zassert_equal(strlen(got_a.signal), sizeof(got_a.signal) - 1);
	zassert_equal(strlen(got_a.unit), sizeof(got_a.unit) - 1);
}

ZTEST(telemetry, test_missing_unit_stays_missing)
{
	zassert_ok(bus::publish("a", "b", {1.0f}));
	zassert_is_null(got_a.view().unit);
}

ZTEST(telemetry, test_timestamp_is_filled_in_when_zero)
{
	k_msleep(25);
	const uint32_t before_ms = k_uptime_get_32();
	zassert_ok(bus::publish("a", "b", {1.0f}));
	zassert_true(got_a.sample.uptime_ms >= before_ms);
	zassert_true(got_a.sample.uptime_ms <= k_uptime_get_32());
}

ZTEST_SUITE(telemetry, NULL, setup, before, NULL, NULL);
