import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import toast from "react-hot-toast";
import DashboardLayout from "../layouts/DashboardLayout";
import { useAuth } from "../context/AuthContext";

const STEPS = ["Received", "Verified", "Assigned", "In Progress", "Resolved"];
const STATUS_TONE = {
  Received: "bg-amber-100 text-amber-800",
  Verified: "bg-blue-100 text-blue-800",
  Assigned: "bg-indigo-100 text-indigo-800",
  "In Progress": "bg-orange-100 text-orange-800",
  Resolved: "bg-green-100 text-green-800",
  Rejected: "bg-red-100 text-red-800",
};
const LAYER_TONE = { pass: "text-green-700", warn: "text-amber-700", fail: "text-red-700" };

function Timeline({ status }) {
  if (status === "Rejected") return <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">Rejected</span>;
  const index = STEPS.indexOf(status);
  return (
    <div className="flex w-56 items-start" aria-label={`Status: ${status}`}>
      {STEPS.map((step, i) => (
        <div key={step} className="relative flex-1 text-center">
          {i > 0 && <span className={`absolute left-[-50%] top-[6px] h-0.5 w-full ${i <= index ? "bg-green-600" : "bg-slate-200"}`} />}
          <span className={`relative z-10 mx-auto block h-3.5 w-3.5 rounded-full ${i < index ? "bg-green-600" : i === index ? "bg-green-600 ring-4 ring-green-200" : "bg-slate-200"}`} />
          <span className="mt-1 block text-[9px] leading-tight text-slate-500">{step}</span>
        </div>
      ))}
    </div>
  );
}

export default function Reports() {
  const { user } = useAuth();
  const isStaff = user?.role !== "Reporter";
  const [reports, setReports] = useState([]);
  const [workers, setWorkers] = useState([]);
  const [trust, setTrust] = useState(null);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(null);
  const [picked, setPicked] = useState({});
  const fileRef = useRef({});

  const refresh = useCallback(async () => {
    try {
      const res = await axios.get("/api/reports");
      setReports(res.data.reports);
      if (isStaff) {
        const w = await axios.get("/api/workers/");
        setWorkers(Array.isArray(w.data) ? w.data : []);
      } else {
        const t = await axios.get("/api/me/trust");
        setTrust(t.data);
      }
    } catch (err) {
      console.log(err);
    } finally {
      setLoading(false);
    }
  }, [isStaff]);

  useEffect(() => {
    const first = setTimeout(refresh, 0);
    return () => clearTimeout(first);
  }, [refresh]);

  const run = async (id, request, success) => {
    setBusy(id);
    try {
      const { data } = await request();
      toast.success(success || data.message);
      window.dispatchEvent(new Event("notifications:refresh"));
      await refresh();
    } catch (err) {
      toast.error(err.response?.data?.message || "That did not work. Please try again.");
    } finally {
      setBusy(null);
    }
  };

  const act = (id, action, extra = {}) => run(id, () => axios.post(`/api/reports/${id}/status`, { action, ...extra }));

  const resolve = async (id, file) => {
    const send = (force) => {
      const form = new FormData();
      if (file) form.append("image", file);
      if (force) form.append("force", "true");
      return axios.post(`/api/reports/${id}/resolve`, form);
    };
    setBusy(id);
    try {
      let response;
      try {
        response = await send(false);
      } catch (err) {
        if (err.response?.data?.needs_override && window.confirm(`${err.response.data.message}\n\nResolve anyway?`)) response = await send(true);
        else throw err;
      }
      const d = response.data;
      toast.success(d.ai_checked ? `Resolved. AI check: potholes ${d.before} → ${d.after}.` : d.message);
      window.dispatchEvent(new Event("notifications:refresh"));
      await refresh();
    } catch (err) {
      if (!err.response?.data?.needs_override) toast.error(err.response?.data?.message || "Could not resolve this complaint.");
    } finally {
      setBusy(null);
    }
  };

  const simulate = () => run("demo", () => axios.post("/api/demo/simulate-days", { days: 8 }));

  const actions = (r) => {
    const disabled = busy === r.id;
    const btn = "rounded-lg px-3 py-1.5 text-xs font-semibold disabled:opacity-50";
    if (!isStaff) {
      return r.status === "Resolved" ? (
        <div className="flex items-center gap-2 text-xs">
          <span className="text-slate-500">Fixed?</span>
          <button disabled={disabled} className={`${btn} bg-green-600 text-white`} onClick={() => run(r.id, () => axios.post(`/api/reports/${r.id}/feedback`, { fixed: true }))}>Yes</button>
          <button disabled={disabled} className={`${btn} bg-red-600 text-white`} onClick={() => run(r.id, () => axios.post(`/api/reports/${r.id}/feedback`, { fixed: false }))}>No</button>
        </div>
      ) : <span className="text-xs text-slate-400">—</span>;
    }
    const fake = <button disabled={disabled} className={`${btn} bg-red-600 text-white`} onClick={() => window.confirm("Mark this complaint as fake? The reporter's trust score will drop.") && act(r.id, "fake")}>Mark fake</button>;
    if (r.status === "Received") return <div className="flex flex-wrap gap-2"><button disabled={disabled} className={`${btn} bg-green-600 text-white`} onClick={() => act(r.id, "verify")}>Verify genuine</button>{fake}</div>;
    if (r.status === "Verified") return (
      <div className="flex flex-wrap items-center gap-2">
        <select className="rounded-lg border px-2 py-1.5 text-xs" value={picked[r.id] || ""} onChange={(e) => setPicked({ ...picked, [r.id]: e.target.value })}>
          <option value="">Choose worker…</option>
          {workers.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.status})</option>)}
        </select>
        <button disabled={disabled || !picked[r.id]} className={`${btn} bg-indigo-600 text-white`} onClick={() => act(r.id, "assign", { worker_id: Number(picked[r.id]) })}>Assign</button>
        {fake}
      </div>
    );
    if (r.status === "Assigned") return <button disabled={disabled} className={`${btn} bg-orange-600 text-white`} onClick={() => act(r.id, "start")}>Start work</button>;
    if (r.status === "In Progress") return (
      <div className="flex flex-wrap gap-2">
        <input ref={(el) => (fileRef.current[r.id] = el)} type="file" accept="image/*" hidden onChange={(e) => e.target.files[0] && resolve(r.id, e.target.files[0])} />
        <button disabled={disabled} className={`${btn} bg-green-600 text-white`} onClick={() => fileRef.current[r.id]?.click()}>Resolve with after photo</button>
        <button disabled={disabled} className={`${btn} border`} onClick={() => resolve(r.id, null)}>Resolve</button>
      </div>
    );
    return <span className="text-xs text-slate-400">—</span>;
  };

  return (
    <DashboardLayout>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold text-green-700">{isStaff ? "Road Analysis Reports" : "My Road Reports"}</h1>
        {user?.role === "Admin" && (
          <button onClick={simulate} className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50" title="Demo tool: ages open complaints by 8 days to show SLA escalation">
            ⏩ Demo: simulate +8 days
          </button>
        )}
      </div>
      <p className="mb-6 text-sm text-slate-500">
        {isStaff ? "Verify complaints, assign work and update the status. The citizen is messaged at every step." : "Track each complaint. You get a message at every step."}
      </p>

      {trust && (
        <div className="mb-6 flex max-w-xl items-center gap-4 rounded-2xl bg-white p-4 shadow">
          <div className="text-3xl font-extrabold text-green-700">{trust.trust}</div>
          <div className="text-sm text-slate-600">
            <b>Your trust score</b> · warnings: {trust.warnings}
            <p className="text-xs text-slate-400">70+ goes straight to the authority. 30–69 is reviewed first. Below 30 pauses submissions.</p>
          </div>
        </div>
      )}

      {loading ? (
        <h2 className="text-xl">Loading...</h2>
      ) : reports.length === 0 ? (
        <h2 className="text-xl text-gray-500">No Reports Found</h2>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full rounded-xl bg-white shadow-lg">
            <thead className="bg-green-600 text-white">
              <tr>
                <th className="p-3">ID</th>
                <th className="p-3">Road</th>
                <th className="p-3">Potholes</th>
                <th className="p-3">Severity</th>
                <th className="p-3">Status</th>
                <th className="p-3">Action</th>
                <th className="p-3">Image</th>
              </tr>
            </thead>
            <tbody>
              {reports.map((r) => (
                <Fragment key={r.id}>
                  <tr className="border-b align-top hover:bg-gray-50">
                    <td className="p-3 text-sm font-semibold">
                      {r.complaint_code}
                      {r.report_count > 1 && <div className="text-[11px] font-normal text-slate-500">{r.report_count} reports</div>}
                    </td>
                    <td className="p-3 text-sm">
                      {r.road_name}
                      <div className="text-xs text-slate-500">{r.area}</div>
                      <button className="mt-1 text-xs font-semibold text-cyan-700" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide details" : "Details"}</button>
                    </td>
                    <td className="p-3 text-center">{r.potholes}</td>
                    <td className="p-3">
                      <span className={`rounded-full px-3 py-1 text-xs text-white ${r.severity === "Low" ? "bg-green-600" : r.severity === "Medium" ? "bg-yellow-500" : "bg-red-600"}`}>{r.severity}</span>
                    </td>
                    <td className="p-3">
                      <Timeline status={r.status} />
                      <div className="mt-2 flex flex-wrap gap-1">
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${STATUS_TONE[r.status]}`}>{r.status}</span>
                        {r.escalated && r.status !== "Resolved" && <span className="rounded-full bg-red-600 px-2 py-0.5 text-[11px] font-semibold text-white">ESCALATED</span>}
                      </div>
                      {r.assigned_team && <div className="mt-1 text-[11px] text-slate-500">Team: {r.assigned_team}</div>}
                    </td>
                    <td className="p-3">{actions(r)}</td>
                    <td className="p-3"><img src={`/api/results/${r.image}`} alt="" className="w-28 rounded-lg border" /></td>
                  </tr>
                  {open === r.id && (
                    <tr className="border-b bg-slate-50">
                      <td colSpan={7} className="p-4 text-sm">
                        <div className="grid gap-4 md:grid-cols-3">
                          <div>
                            <p className="font-semibold">Analysis</p>
                            <p className="text-slate-600">Score {r.score}/100 · {r.condition} · confidence {r.confidence}%</p>
                            <p className="text-slate-600">{r.recommendation}</p>
                            <p className="mt-1 text-xs text-slate-400">{r.analysis_time} · open for {r.age_days} days</p>
                            {r.after_image && <img src={`/api/results/${r.after_image}`} alt="After repair" className="mt-2 w-40 rounded-lg border" />}
                          </div>
                          <div>
                            <p className="font-semibold">Verification {r.authenticity_score != null && `(authenticity ${r.authenticity_score}/100, ${r.decision})`}</p>
                            {r.verification.length === 0 && <p className="text-slate-500">Recorded by staff.</p>}
                            {r.verification.map((l) => (
                              <p key={l.name} className={`text-xs ${LAYER_TONE[l.status]}`}><b>{l.name}:</b> {l.detail}</p>
                            ))}
                          </div>
                          <div>
                            <p className="font-semibold">History</p>
                            {r.history.map((h, i) => (
                              <p key={i} className="text-xs text-slate-600">
                                <b>{h.status}</b> · {new Date(h.created_at).toLocaleString()} {h.note && `· ${h.note}`}
                              </p>
                            ))}
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </DashboardLayout>
  );
}
