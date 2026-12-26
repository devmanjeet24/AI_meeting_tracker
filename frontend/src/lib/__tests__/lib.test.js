import { describe, it, expect } from "vitest"
import { phase, endOf, dayKey } from "../time"
import { useCountdownText, dueChip } from "../dash"
import { isManagerUp, isAdminUp, assignableRoles, canManageTarget } from "../roles"
import { errorMessage } from "../ui"

const at = (min, base = new Date("2030-01-01T10:00:00Z")) => new Date(base.getTime() + min * 60000)
const meeting = { scheduled_at: "2030-01-01T10:00:00Z", duration_min: 30 }

describe("meeting phase", () => {
  it("walks upcoming -> soon -> live -> past", () => {
    expect(phase(meeting, at(-120))).toBe("upcoming")
    expect(phase(meeting, at(-5))).toBe("soon")
    expect(phase(meeting, at(10))).toBe("live")
    expect(phase(meeting, at(31))).toBe("past")
  })
  it("defaults to 30 minutes", () => {
    expect(endOf({ scheduled_at: "2030-01-01T10:00:00Z" }).toISOString()).toBe("2030-01-01T10:30:00.000Z")
  })
  it("dayKey pads month and day", () => {
    expect(dayKey("2030-03-05T12:00:00")).toBe("2030-03-05")
  })
})

describe("countdown text", () => {
  it("handles null, live, minutes, hours and days", () => {
    expect(useCountdownText(null, new Date())).toBeNull()
    expect(useCountdownText(meeting, at(5)).text).toBe("Live now")
    expect(useCountdownText(meeting, at(-30)).text).toBe("in 30 min")
    expect(useCountdownText(meeting, at(-30)).hot).toBe(false)
    expect(useCountdownText(meeting, at(-5)).hot).toBe(true)
    expect(useCountdownText(meeting, at(-150)).text).toBe("in 2h 30m")
    expect(useCountdownText(meeting, at(-24 * 60)).text).toBe("tomorrow")
    expect(useCountdownText(meeting, at(-3 * 24 * 60)).text).toBe("in 3 days")
  })
})

describe("due chip", () => {
  it("labels overdue, today, tomorrow, soon and none", () => {
    expect(dueChip({ overdue: true, due_in_days: -3 }).text).toBe("Overdue 3d")
    expect(dueChip({ overdue: true }).text).toBe("Overdue")
    expect(dueChip({ due_in_days: 0 }).text).toBe("Today")
    expect(dueChip({ due_in_days: 1 }).text).toBe("Tomorrow")
    expect(dueChip({ due_in_days: 4 }).text).toBe("in 4 days")
    expect(dueChip({}).text).toBe("No date")
  })
})

describe("roles", () => {
  it("knows who can manage whom", () => {
    expect(isManagerUp("manager")).toBe(true)
    expect(isManagerUp("member")).toBe(false)
    expect(isAdminUp("admin")).toBe(true)
    expect(isAdminUp("manager")).toBe(false)
    expect(assignableRoles("owner")).toEqual(["admin", "manager", "member"])
    expect(assignableRoles("member")).toEqual([])
    expect(canManageTarget("owner", "owner")).toBe(false)
    expect(canManageTarget("admin", "admin")).toBe(false)
    expect(canManageTarget("admin", "member")).toBe(true)
    expect(canManageTarget("manager", "member")).toBe(false)
  })
})

describe("errorMessage", () => {
  it("prefers the server message, falls back otherwise", () => {
    expect(errorMessage({ response: { data: { error: "Nope" } } }, "x")).toBe("Nope")
    expect(errorMessage({}, "fallback")).toBe("fallback")
    expect(errorMessage(undefined, "fallback")).toBe("fallback")
  })
})
