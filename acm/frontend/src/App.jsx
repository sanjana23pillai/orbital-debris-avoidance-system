import React from 'react';
import Dashboard from './components/Dashboard';

export default function App() {
  return (
    <div className="app-shell">
      <div className="space-backdrop" aria-hidden="true">
        <div className="space-backdrop__nebula space-backdrop__nebula--cyan" />
        <div className="space-backdrop__nebula space-backdrop__nebula--amber" />
        <div className="space-backdrop__grid" />
        <div className="space-backdrop__noise" />
        <svg className="space-backdrop__arcs" viewBox="0 0 1600 1200" preserveAspectRatio="none">
          <ellipse cx="830" cy="520" rx="720" ry="260" />
          <ellipse cx="760" cy="620" rx="560" ry="410" />
          <ellipse cx="940" cy="500" rx="410" ry="720" />
        </svg>
      </div>
      <Dashboard />
    </div>
  );
}
