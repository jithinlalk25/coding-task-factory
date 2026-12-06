import { useRef, useState, type ReactNode } from "react";

/** A button that asks before doing something with side effects (stop a run, start setup). */
export function ConfirmButton({
  label,
  title,
  body,
  confirmLabel,
  onConfirm,
  className = "btn",
  danger,
  disabled,
}: {
  label: ReactNode;
  title: string;
  body: ReactNode;
  confirmLabel: string;
  onConfirm: () => Promise<void>;
  className?: string;
  danger?: boolean;
  disabled?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const go = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await onConfirm();
      ref.current?.close();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" className={className} disabled={disabled} onClick={() => {
        setError(undefined); // an error from an earlier try does not belong to this one
        ref.current?.showModal();
      }}>
        {label}
      </button>
      <dialog ref={ref} aria-label={title}>
        <div className="dlg-head"><h2>{title}</h2></div>
        <div className="dlg-body">
          {body}
          {error && <p className="callout fail" role="alert">{error}</p>}
        </div>
        <div className="dlg-foot">
          <button type="button" className="btn" onClick={() => ref.current?.close()}>Cancel</button>
          <button type="button" className={`btn ${danger ? "btn-danger" : "btn-primary"}`} onClick={go} disabled={busy}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </dialog>
    </>
  );
}
