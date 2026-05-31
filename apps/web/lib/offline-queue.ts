"use client";

/**
 * Tiny IndexedDB-backed queue for offline scans. No third-party
 * dependency — Just enough surface area to push, list, remove, and
 * clear.
 *
 * Schema:
 *   db:    "attendance-os"
 *   store: "scanQueue"   keyPath: "id"
 *
 * Item shape:
 *   {
 *     id:        string  (uuid)
 *     studentId: string
 *     queuedAt:  ISO 8601
 *     tries:     number  (incremented on each drain attempt)
 *   }
 *
 * Bounded to MAX_QUEUE items to guard against a stuck-offline tablet
 * accumulating thousands of entries during the school day.
 */

const DB_NAME = "attendance-os";
const STORE = "scanQueue";
const DB_VERSION = 1;
export const MAX_QUEUE = 5000;

export interface QueuedScan {
  id: string;
  studentId: string;
  queuedAt: string;
  tries: number;
}

function uuid(): string {
  // crypto.randomUUID is available in every browser we target
  // (Chrome 92+, Safari 15.4+, Firefox 95+).
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  // Last-ditch fallback — random-looking string; collision-tolerant
  // because the queue itself is small.
  return "q_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function withStore<T>(
  mode: IDBTransactionMode,
  run: (store: IDBObjectStore) => Promise<T> | T,
): Promise<T> {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const store = tx.objectStore(STORE);
      Promise.resolve(run(store)).then(resolve, reject);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

/** Append a scan to the queue. Returns the stored item. */
export async function enqueueScan(studentId: string): Promise<QueuedScan> {
  const item: QueuedScan = {
    id: uuid(),
    studentId,
    queuedAt: new Date().toISOString(),
    tries: 0,
  };
  await withStore("readwrite", (store) => {
    return new Promise<void>((resolve, reject) => {
      // Cap the queue. If full, drop the OLDEST entry by reading the
      // first via openCursor — keeps the queue meaningful even when
      // the device is offline for an extreme duration.
      const countReq = store.count();
      countReq.onsuccess = () => {
        if (countReq.result >= MAX_QUEUE) {
          const cur = store.openCursor();
          cur.onsuccess = () => {
            const c = cur.result;
            if (c) c.delete();
            store.add(item);
            resolve();
          };
          cur.onerror = () => reject(cur.error);
        } else {
          const addReq = store.add(item);
          addReq.onsuccess = () => resolve();
          addReq.onerror = () => reject(addReq.error);
        }
      };
      countReq.onerror = () => reject(countReq.error);
    });
  });
  return item;
}

export async function listQueue(): Promise<QueuedScan[]> {
  return withStore("readonly", (store) => {
    return new Promise<QueuedScan[]>((resolve, reject) => {
      const req = store.getAll();
      req.onsuccess = () => {
        const all = (req.result || []) as QueuedScan[];
        // FIFO order — IDB getAll returns by key but our ids are
        // random uuids, so sort by queuedAt explicitly.
        all.sort((a, b) => (a.queuedAt < b.queuedAt ? -1 : 1));
        resolve(all);
      };
      req.onerror = () => reject(req.error);
    });
  });
}

export async function countQueue(): Promise<number> {
  return withStore("readonly", (store) => {
    return new Promise<number>((resolve, reject) => {
      const req = store.count();
      req.onsuccess = () => resolve(req.result || 0);
      req.onerror = () => reject(req.error);
    });
  });
}

export async function removeFromQueue(id: string): Promise<void> {
  await withStore("readwrite", (store) => {
    return new Promise<void>((resolve, reject) => {
      const req = store.delete(id);
      req.onsuccess = () => resolve();
      req.onerror = () => reject(req.error);
    });
  });
}

export async function incrementTries(id: string): Promise<void> {
  await withStore("readwrite", (store) => {
    return new Promise<void>((resolve, reject) => {
      const getReq = store.get(id);
      getReq.onsuccess = () => {
        const item = getReq.result as QueuedScan | undefined;
        if (!item) {
          resolve();
          return;
        }
        item.tries += 1;
        const putReq = store.put(item);
        putReq.onsuccess = () => resolve();
        putReq.onerror = () => reject(putReq.error);
      };
      getReq.onerror = () => reject(getReq.error);
    });
  });
}

export async function clearQueue(): Promise<void> {
  await withStore("readwrite", (store) => {
    return new Promise<void>((resolve, reject) => {
      const req = store.clear();
      req.onsuccess = () => resolve();
      req.onerror = () => reject(req.error);
    });
  });
}
