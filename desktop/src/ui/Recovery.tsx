import { Component, type ReactNode } from "react";
import { Button, Sygnet } from "./kit";

export class Recovery extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="flex h-full flex-col items-center justify-center gap-4 bg-surface p-8">
        <Sygnet />
        <h1 className="display text-2xl">The workspace couldn’t load</h1>
        <p className="max-w-sm text-center text-muted">
          Reload the window to reconnect to Core. Unsaved drafts in this window will be lost.
        </p>
        <Button variant="primary" onClick={() => location.reload()}>
          Reload workspace
        </Button>
      </main>
    );
  }
}
