import { Component, type ErrorInfo, type ReactNode } from "react";

/** Keeps one broken page from blanking the whole app; resets when the route changes. */
export default class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page error", error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="rounded-lg border border-red-200 bg-white p-6">
        <h2 className="text-sm font-semibold text-slate-900">This page couldn't be displayed</h2>
        <p className="mt-1 text-sm text-slate-600">{this.state.error.message}</p>
        <button className="mt-4 text-sm font-medium text-accent-700 hover:underline" onClick={() => location.reload()}>Reload</button>
      </div>
    );
  }
}
