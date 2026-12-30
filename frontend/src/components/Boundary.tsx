// A part whose file does not arrive must not blank the page. React keeps the failure: only a reload tries again.
import { Component, type ReactNode } from "react";

export class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="notice">
        <p>Il grafico non si è caricato. Controlla la connessione.</p>
        <button type="button" className="link" onClick={() => window.location.reload()}>
          Ricarica la pagina
        </button>
      </div>
    );
  }
}
