import { describe, expect, it } from "vitest";
import { MAX_QUEUE, type QueuedAction, type QueueStore, enqueue, flushQueue } from "@/features/driver/offlineQueue";

function mem(): QueueStore & { m: Map<string, QueuedAction> } {
  const m = new Map<string, QueuedAction>();
  return { m, all: async () => [...m.values()], put: async (a) => void m.set(a.id, a), remove: async (id) => void m.delete(id) };
}
const act = (id: string, userId = "u"): QueuedAction => ({ id, userId, path: "/x", body: {}, label: id, createdAt: 0 });
const statusOf = (e: unknown) => (e as { status?: number }).status;

describe("offline queue", () => {
  it("is bounded", async () => {
    const s = mem();
    for (let i = 0; i < MAX_QUEUE; i++) await enqueue(s, act(String(i)));
    await expect(enqueue(s, act("x"))).rejects.toThrow("OFFLINE_QUEUE_FULL");
  });

  it("stops on network errors and keeps order", async () => {
    const s = mem();
    await enqueue(s, act("a"));
    await enqueue(s, act("b"));
    const seen: string[] = [];
    await flushQueue(s, "u", async (a) => { seen.push(a.id); throw new Error("net"); }, statusOf);
    expect(seen).toEqual(["a"]);
    expect(s.m.size).toBe(2);
  });

  it("parks rejected actions and sends the rest for the current user only", async () => {
    const s = mem();
    await enqueue(s, act("bad"));
    await enqueue(s, act("ok"));
    await enqueue(s, act("other", "v"));
    const r = await flushQueue(s, "u", async (a) => { if (a.id === "bad") throw Object.assign(new Error("no"), { status: 409 }); }, statusOf);
    expect(r).toEqual({ sent: 1, failed: 1 });
    expect(s.m.get("bad")?.error).toBe("no");
    expect(s.m.has("other")).toBe(true);
  });
});
