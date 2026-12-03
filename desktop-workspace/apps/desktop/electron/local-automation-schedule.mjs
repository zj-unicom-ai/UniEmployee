/** Local wall-clock schedule calculation. Missing DST minutes are skipped and
 * the first occurrence of a repeated wall-clock minute is used. */
const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

export function validateSchedule(value) {
  if (!value || typeof value !== "object" || !["once", "daily", "weekly"].includes(value.kind)) throw new Error("不支持的计划类型")
  if (typeof value.timezone !== "string") throw new Error("请选择时区")
  try { new Intl.DateTimeFormat("en", { timeZone: value.timezone }).format(0) } catch { throw new Error("无效的时区") }
  if (value.kind === "once") {
    if (!Number.isSafeInteger(value.at) || value.at <= 0) throw new Error("请选择有效的运行时间")
    return { kind: "once", timezone: value.timezone, at: value.at }
  }
  if (!Number.isInteger(value.hour) || value.hour < 0 || value.hour > 23 || !Number.isInteger(value.minute) || value.minute < 0 || value.minute > 59) throw new Error("运行时间无效")
  if (value.kind === "daily") return { kind: "daily", timezone: value.timezone, hour: value.hour, minute: value.minute }
  if (!Array.isArray(value.daysOfWeek) || !value.daysOfWeek.length || value.daysOfWeek.some(day => !Number.isInteger(day) || day < 0 || day > 6)) throw new Error("请选择有效的星期")
  return { kind: "weekly", timezone: value.timezone, hour: value.hour, minute: value.minute, daysOfWeek: [...new Set(value.daysOfWeek)].sort() }
}

export function nextScheduledAt(schedule, after) {
  if (schedule.kind === "once") return schedule.at > after ? schedule.at : null
  const formatter = new Intl.DateTimeFormat("en-US", { timeZone: schedule.timezone, year: "numeric", month: "2-digit", day: "2-digit", weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
  const parts = (time) => Object.fromEntries(formatter.formatToParts(time).map(part => [part.type, part.value]))
  let cursor = Math.floor(after / 60000) * 60000 + 60000
  // A weekly occurrence in a spring-forward gap needs another full week.
  const end = cursor + 16 * 24 * 60 * 60000
  for (; cursor < end; cursor += 60000) {
    const p = parts(cursor)
    if (Number(p.hour) !== schedule.hour || Number(p.minute) !== schedule.minute || (schedule.kind === "weekly" && !schedule.daysOfWeek.includes(weekdays.indexOf(p.weekday)))) continue
    // A repeated civil time must not execute twice when clocks move back.
    let repeated = false
    for (let offset = 1; offset <= 180; offset += 1) {
      const earlier = parts(cursor - offset * 60000)
      if (earlier.year === p.year && earlier.month === p.month && earlier.day === p.day && earlier.hour === p.hour && earlier.minute === p.minute) { repeated = true; break }
    }
    if (!repeated) return cursor
  }
  return null
}
