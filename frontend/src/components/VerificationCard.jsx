const ICON = { pass: "✓", warn: "!", fail: "✕" };
const TONE = {
  pass: "bg-green-100 text-green-700",
  warn: "bg-amber-100 text-amber-700",
  fail: "bg-red-100 text-red-700",
};

/** Shows the fake-complaint check: authenticity gauge + one row per verification layer. */
export default function VerificationCard({ data }) {
  const ok = data.success !== false;
  const score = Math.round(data.authenticity_score ?? 0);
  const gauge = score >= 70 ? "#16a34a" : score >= 40 ? "#d97706" : "#dc2626";
  const decisionText = {
    "Auto-Verified": "Auto-verified. It goes straight to the authority.",
    "Manual Review": "Needs a quick human review before work is assigned.",
    Merged: "Merged with an existing complaint for the same spot.",
    Rejected: "Rejected.",
  }[data.decision] || data.decision;

  return (
    <div className={`mb-6 rounded-2xl border bg-white p-6 shadow-lg ${ok ? "border-green-200" : "border-red-200"}`}>
      <div className="flex flex-wrap items-center gap-6">
        <div
          className="grid h-28 w-28 shrink-0 place-items-center rounded-full"
          style={{ background: `conic-gradient(${gauge} ${score * 3.6}deg, #e5e7eb 0)` }}
          role="img"
          aria-label={`Authenticity score ${score} out of 100`}
        >
          <div className="grid h-20 w-20 place-items-center rounded-full bg-white">
            <span className="text-2xl font-extrabold text-slate-800">{score}</span>
          </div>
        </div>
        <div className="min-w-0 flex-1">
          <h2 className={`text-xl font-bold ${ok ? "text-green-700" : "text-red-700"}`}>
            {ok ? "Complaint registered" : "Complaint not verified"}
            {data.complaint_code && <span className="ml-2 rounded-lg bg-slate-100 px-2 py-0.5 text-sm text-slate-700">{data.complaint_code}</span>}
          </h2>
          <p className="mt-1 text-sm text-slate-600">{ok ? decisionText : data.message}</p>
          {!ok && data.warning && <p className="mt-2 text-sm font-semibold text-amber-700">{data.warning}</p>}
          <p className="mt-1 text-xs text-slate-400">Authenticity score: how likely this is a genuine report.</p>
        </div>
      </div>

      {ok && (
        <div className="mt-4 max-w-md rounded-2xl rounded-bl-sm bg-green-50 px-4 py-3 text-sm text-green-900">
          📩 {data.message}
          <p className="mt-1 text-[11px] text-green-700/70">SMS sent to the reporter. You will get another message when the authority acts.</p>
        </div>
      )}

      <ul className="mt-5 divide-y divide-slate-100">
        {(data.verification || []).map((layer) => (
          <li key={layer.name} className="flex gap-3 py-2.5">
            <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-bold ${TONE[layer.status]}`}>{ICON[layer.status]}</span>
            <div>
              <p className="text-sm font-semibold text-slate-800">{layer.name}</p>
              <p className="text-xs text-slate-500">{layer.detail}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
