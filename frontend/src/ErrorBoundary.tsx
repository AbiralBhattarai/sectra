import { Component, type ReactNode } from "react";

interface Props {
  label: string;
  children: ReactNode;
}

/** Keeps a crash in one panel from unmounting the whole app; shows the error instead. */
export class ErrorBoundary extends Component<Props, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error(`${this.props.label} crashed:`, error);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="editor-empty" role="alert">
        <div className="empty-copy">
          <h2>The {this.props.label.toLowerCase()} hit an error</h2>
          <p className="task-error">{this.state.error.message}</p>
          <div>
            <button type="button" className="primary" onClick={() => this.setState({ error: null })}>
              Try again
            </button>
          </div>
        </div>
      </div>
    );
  }
}
