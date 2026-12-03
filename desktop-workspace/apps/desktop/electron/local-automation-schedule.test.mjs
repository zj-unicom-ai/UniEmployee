import { test } from "node:test"
import assert from "node:assert/strict"
import { nextScheduledAt, validateSchedule } from "./local-automation-schedule.mjs"

test("daily schedules use their own time zone", () => {
  const schedule = validateSchedule({ kind: "daily", timezone: "Asia/Shanghai", hour: 9, minute: 30 })
  assert.equal(new Date(nextScheduledAt(schedule, Date.parse("2026-11-22T00:00:00Z"))).toISOString(), "2026-11-22T01:30:00.000Z")
})

test("DST gaps are skipped and repeated times run once", () => {
  const schedule = validateSchedule({ kind: "daily", timezone: "America/New_York", hour: 1, minute: 30 })
  assert.equal(new Date(nextScheduledAt(schedule, Date.parse("2026-11-01T05:30:00Z"))).toISOString(), "2026-11-02T06:30:00.000Z")
  const gap = validateSchedule({ kind: "daily", timezone: "America/New_York", hour: 2, minute: 30 })
  assert.equal(new Date(nextScheduledAt(gap, Date.parse("2026-03-08T05:00:00Z"))).toISOString(), "2026-03-09T06:30:00.000Z")
})

test("weekly and once schedules reject invalid input and respect time", () => {
  assert.throws(() => validateSchedule({ kind: "weekly", timezone: "UTC", hour: 9, minute: 0, daysOfWeek: [] }))
  const weekly = validateSchedule({ kind: "weekly", timezone: "UTC", hour: 9, minute: 0, daysOfWeek: [1] })
  assert.equal(new Date(nextScheduledAt(weekly, Date.parse("2026-11-22T00:00:00Z"))).toISOString(), "2026-11-23T09:00:00.000Z")
  assert.equal(nextScheduledAt(validateSchedule({ kind: "once", timezone: "UTC", at: 1000 }), 1000), null)
})
