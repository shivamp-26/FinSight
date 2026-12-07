import { useState } from "react";
import { downloadReport } from "../api";

export default function ReportDownload({ reportId }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function download() {
    setBusy(true);
    setError("");
    try {
      await downloadReport(reportId);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
      <button type="button" className="download-btn" onClick={download} disabled={busy}>
        {busy ? "Downloading…" : "Download Full Audit Report (PDF)"}
      </button>
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
