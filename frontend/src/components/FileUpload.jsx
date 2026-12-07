import { useCallback, useRef, useState } from "react";

export default function FileUpload({ onFileSelected, disabled }) {
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef(null);

  const handleFiles = useCallback(
    (files) => {
      const file = files?.[0];
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".csv")) {
        setError("Choose a file with a .csv extension.");
        return;
      }
      setError("");
      onFileSelected(file);
    },
    [onFileSelected]
  );

  return (
    <div
      className={`dropzone ${isDragging ? "dropzone--active" : ""} ${disabled ? "dropzone--disabled" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        if (!disabled) handleFiles(e.dataTransfer.files);
      }}
    >
      <input
        ref={inputRef}
        type="file"
        aria-label="Transaction ledger CSV"
        accept=".csv"
        hidden
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = "";
        }}
        disabled={disabled}
      />
      <button type="button" className="primary" disabled={disabled} onClick={() => inputRef.current?.click()}>Choose CSV file</button>
      <p className="dropzone__subtitle">Or drop a CSV here</p>
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
