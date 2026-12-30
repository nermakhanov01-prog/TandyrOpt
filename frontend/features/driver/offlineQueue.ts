export const MAX_QUEUE = 100;

export interface QueuedAction {
  id: string;
  userId: string;
  path: string;
  body: unknown;
  label: string;
  createdAt: number;
  error?: string;
}

export interface QueueStore {
  all(): Promise<QueuedAction[]>;
  put(a: QueuedAction): Promise<void>;
  remove(id: string): Promise<void>;
}

export function indexedDbStore(): QueueStore {
  const open = () =>
    new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open("tandyropt-driver", 1);
      req.onupgradeneeded = () => req.result.createObjectStore("queue", { keyPath: "id" });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  const tx = async <T,>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> => {
    const db = await open();
    return new Promise<T>((resolve, reject) => {
      const t = db.transaction("queue", mode);
      const req = fn(t.objectStore("queue"));
      t.oncomplete = () => { db.close(); resolve(req.result); };
      t.onerror = () => { db.close(); reject(t.error); };
    });
  };
  return {
    all: async () => (await tx("readonly", (s) => s.getAll() as IDBRequest<QueuedAction[]>)).sort((a, b) => a.createdAt - b.createdAt),
    put: async (a) => { await tx("readwrite", (s) => s.put(a)); },
    remove: async (id) => { await tx("readwrite", (s) => s.delete(id)); },
  };
}

export async function enqueue(store: QueueStore, action: QueuedAction): Promise<void> {
  const items = await store.all();
  if (items.length >= MAX_QUEUE) throw new Error("OFFLINE_QUEUE_FULL");
  await store.put(action);
}

/** Retry only when the server could not process the request. */
export function isRetryable(status: number | undefined): boolean {
  return status === undefined || status >= 500 || status === 429 || status === 401 || status === 408;
}

export async function flushQueue(
  store: QueueStore,
  userId: string,
  send: (a: QueuedAction) => Promise<void>,
  statusOf: (e: unknown) => number | undefined
): Promise<{ sent: number; failed: number }> {
  let sent = 0;
  let failed = 0;
  for (const a of await store.all()) {
    if (a.userId !== userId || a.error) continue;
    try {
      await send(a);
      await store.remove(a.id);
      sent++;
    } catch (e) {
      if (isRetryable(statusOf(e))) break;
      await store.put({ ...a, error: e instanceof Error ? e.message : String(e) });
      failed++;
    }
  }
  return { sent, failed };
}
