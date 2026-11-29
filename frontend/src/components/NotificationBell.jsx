import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import toast from "react-hot-toast";

const POLL_MS = 15000;

export default function NotificationBell() {
  const [items, setItems] = useState([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [ring, setRing] = useState(false);
  const lastId = useRef(null);
  const box = useRef(null);

  const load = useCallback(async () => {
    try {
      const { data } = await axios.get("/api/notifications", { params: { limit: 8 } });
      const list = data.notifications || [];
      const newest = list[0]?.id ?? 0;
      if (lastId.current !== null && newest > lastId.current) {
        list
          .filter((n) => n.id > lastId.current && !n.is_read)
          .slice(0, 3)
          .reverse()
          .forEach((n) => toast(n.message, { icon: "📩", duration: 6000 }));
        setRing(true);
        setTimeout(() => setRing(false), 900);
      }
      lastId.current = Math.max(newest, lastId.current ?? 0);
      setItems(list);
      setUnread(data.unread || 0);
    } catch {
      /* the bell stays quiet when the API is unreachable */
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(load, 0);
    const timer = setInterval(load, POLL_MS);
    const refresh = () => load();
    window.addEventListener("notifications:refresh", refresh);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
      window.removeEventListener("notifications:refresh", refresh);
    };
  }, [load]);

  useEffect(() => {
    const close = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const markAll = async () => {
    await axios.post("/api/notifications/read", {});
    load();
  };

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={`Notifications, ${unread} unread`}
        className={`relative rounded-full border border-slate-200 px-3 py-2 text-lg hover:bg-slate-50 ${ring ? "animate-bounce" : ""}`}
      >
        🔔
        {unread > 0 && (
          <span className="absolute -right-1 -top-1 rounded-full bg-red-600 px-1.5 text-[10px] font-bold text-white">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-80 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <strong className="text-sm text-slate-800">Notifications</strong>
            {unread > 0 && (
              <button type="button" onClick={markAll} className="text-xs font-semibold text-cyan-700">
                Mark all read
              </button>
            )}
          </div>
          <div className="max-h-80 overflow-y-auto">
            {items.length === 0 && <p className="p-4 text-sm text-slate-500">No notifications yet.</p>}
            {items.map((n) => (
              <div key={n.id} className={`border-b px-4 py-3 text-sm ${n.is_read ? "text-slate-500" : "bg-cyan-50 text-slate-800"}`}>
                <p>{n.message}</p>
                <p className="mt-1 text-[11px] text-slate-400">{new Date(n.created_at).toLocaleString()}</p>
              </div>
            ))}
          </div>
          <Link to="/notifications" onClick={() => setOpen(false)} className="block border-t px-4 py-3 text-center text-sm font-semibold text-cyan-700 hover:bg-slate-50">
            View all messages
          </Link>
        </div>
      )}
    </div>
  );
}
