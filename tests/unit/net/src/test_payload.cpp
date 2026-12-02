// Wire format: JSON payloads and MQTT topics (docs/mqtt.md).
#include "net/mqtt/payload.h"
#include "net/mqtt/topic.h"

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>
#include <cerrno>
#include <cfloat>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <initializer_list>

using net::mqtt::format_json;
using net::mqtt::format_status;
using net::mqtt::Quality;
using net::mqtt::Sample;
namespace topic = net::mqtt::topic;

namespace {

void expect_json(const Sample &s, const char *want)
{
	char buf[128];
	const int n = format_json(buf, sizeof(buf), s);
	zassert_equal(n, (int)strlen(want), "length %d for %s", n, want);
	zassert_str_equal(buf, want);
}

} // namespace

ZTEST(payload, test_value_unit_quality_time)
{
	expect_json({12.5f, "bar", Quality::Good, 123456},
		    "{\"v\":12.5,\"u\":\"bar\",\"q\":\"good\",\"t\":123456}");
}

ZTEST(payload, test_unit_is_omitted_when_null_or_empty)
{
	expect_json({1.0f, nullptr, Quality::Good, 7}, "{\"v\":1,\"q\":\"good\",\"t\":7}");
	expect_json({1.0f, "", Quality::Good, 7}, "{\"v\":1,\"q\":\"good\",\"t\":7}");
}

ZTEST(payload, test_quality_strings)
{
	expect_json({0.0f, nullptr, Quality::Uncertain, 1}, "{\"v\":0,\"q\":\"uncertain\",\"t\":1}");
	expect_json({0.0f, nullptr, Quality::Bad, 1}, "{\"v\":0,\"q\":\"bad\",\"t\":1}");
}

ZTEST(payload, test_non_finite_values_become_bad_zero)
{
	const float values[] = {NAN, INFINITY, -INFINITY};
	for (float v : values) {
		expect_json({v, "bar", Quality::Good, 5},
			    "{\"v\":0,\"u\":\"bar\",\"q\":\"bad\",\"t\":5}");
	}
}

ZTEST(payload, test_number_formatting_extremes)
{
	expect_json({-0.5f, nullptr, Quality::Good, 0}, "{\"v\":-0.5,\"q\":\"good\",\"t\":0}");
	expect_json({FLT_MAX, nullptr, Quality::Good, UINT32_MAX},
		    "{\"v\":3.40282e+38,\"q\":\"good\",\"t\":4294967295}");
	expect_json({1.0f / 3.0f, nullptr, Quality::Good, 0},
		    "{\"v\":0.333333,\"q\":\"good\",\"t\":0}");
}

ZTEST(payload, test_overflow_returns_enospc)
{
	const Sample s = {12.5f, "bar", Quality::Good, 123456};
	char full[128];
	const int n = format_json(full, sizeof(full), s);
	zassert_true(n > 0);

	char buf[128];
	zassert_equal(format_json(buf, n + 1, s), n, "exact fit (with NUL) must succeed");
	zassert_equal(format_json(buf, n, s), -ENOSPC, "no room for the NUL");
	zassert_equal(format_json(buf, 1, s), -ENOSPC);
	zassert_equal(format_json(nullptr, 0, s), -ENOSPC);
}

ZTEST(payload, test_overflow_does_not_write_past_the_buffer)
{
	char buf[32];
	memset(buf, 0x5a, sizeof(buf));
	zassert_equal(format_json(buf, 8, {12.5f, "bar", Quality::Good, 1}), -ENOSPC);
	for (size_t i = 8; i < sizeof(buf); i++) {
		zassert_equal(buf[i], 0x5a, "byte %zu overwritten", i);
	}
}

ZTEST(payload, test_status_payload)
{
	for (bool online : {true, false}) {
		char buf[128], want[128];
		const uint32_t t = k_uptime_get_32(); // simulated time does not advance here
		const int n = format_status(buf, sizeof(buf), online);
		snprintf(want, sizeof(want), "{\"state\":\"%s\",\"board\":\"%s\",\"uptime_ms\":%u}",
			 online ? "online" : "offline", CONFIG_BOARD, (unsigned)t);
		zassert_equal(n, (int)strlen(want));
		zassert_str_equal(buf, want);
	}
	char small[10];
	zassert_equal(format_status(small, sizeof(small), true), -ENOSPC);
}

ZTEST(payload, test_topics)
{
	char buf[96];
	zassert_true(topic::status(buf, sizeof(buf)) > 0);
	zassert_str_equal(buf, "embedded_sim/unit-01/status");
	zassert_true(topic::telemetry(buf, sizeof(buf), "pumps", "pressure") > 0);
	zassert_str_equal(buf, "embedded_sim/unit-01/pumps/pressure");
}

ZTEST(payload, test_topic_truncation_is_reported)
{
	char buf[12];
	const int n = topic::telemetry(buf, sizeof(buf), "pumps", "pressure");
	zassert_true(n >= (int)sizeof(buf), "snprintf semantics: needed length");
	zassert_equal(strlen(buf), sizeof(buf) - 1, "always terminated");
}

ZTEST_SUITE(payload, NULL, NULL, NULL, NULL, NULL);
