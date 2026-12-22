import { Component, type ReactNode } from "react";
import { Button, Dog } from "./kit";

export class Recovery extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="flex h-full flex-col justify-center gap-5 bg-surface p-[8%]">
        <Dog height={72} mood="asleep" />
        <h1 className="display text-[34px]">The workspace couldn’t load</h1>
        <p className="max-w-[46ch] text-[14px] leading-relaxed text-muted">
          Reload the window to reconnect to Core. Unsaved drafts in this window will be lost.
        </p>
        <Button className="self-start" variant="primary" size="lg" onClick={() => location.reload()}>
          Reload workspace
        </Button>
      </main>
    );
  }
}
