import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

type Props = { title: string; close: () => void; children: ReactNode };

export function Dialog({ title, children, close }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog className="dialog" ref={ref} aria-label={title} onCancel={close}
      onClick={e => { if (e.target === ref.current) close(); }}>
      <div className="dialog-inner">
        <header><h2>{title}</h2>
          <button type="button" className="icon-btn" aria-label="Закрыть" onClick={close}><X size={20} /></button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
