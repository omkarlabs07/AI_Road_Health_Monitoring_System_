import { useEffect, useState } from "react";
import axios from "axios";
import DashboardLayout from "../layouts/DashboardLayout";

export default function Notifications() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    axios
      .get("/api/notifications", { params: { limit: 100 } })
      .then(async ({ data }) => {
        setItems(data.notifications || []);
        if (data.unread) {
          await axios.post("/api/notifications/read", {});
          window.dispatchEvent(new Event("notifications:refresh"));
        }
      })
      .catch(() => setItems([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <DashboardLayout>
      <h1 className="mb-1 text-3xl font-bold text-green-700">Messages</h1>
      <p className="mb-6 text-sm text-slate-500">
        Every update on your complaints, shown the way it reaches your phone. In production the same message goes out through an SMS or WhatsApp provider.
      </p>
      {loading ? (
        <p>Loading…</p>
      ) : items.length === 0 ? (
        <p className="text-slate-500">No messages yet. Report a road issue and updates will appear here.</p>
      ) : (
        <div className="max-w-xl space-y-3">
          {items.map((n) => (
            <div key={n.id} className={`rounded-2xl rounded-bl-sm px-4 py-3 text-sm shadow-sm ${n.channel === "Alert" ? "bg-red-50 text-red-900" : "bg-green-50 text-green-900"}`}>
              <p>{n.message}</p>
              <p className="mt-1 text-[11px] opacity-60">
                {n.channel} · {new Date(n.created_at).toLocaleString()}
                {n.complaint_code ? ` · ${n.complaint_code}` : ""}
              </p>
            </div>
          ))}
        </div>
      )}
    </DashboardLayout>
  );
}
