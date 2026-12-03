import { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Database, HardDrive, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { CapabilitiesData } from "../types/api";

function StatusBadge({ available }: { available: boolean }) {
  return available ? (
    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
      <CheckCircle2 className="h-3.5 w-3.5" />
      Available
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
      <XCircle className="h-3.5 w-3.5" />
      Not Installed
    </span>
  );
}

export function SystemStatusPage() {
  const [caps, setCaps] = useState<CapabilitiesData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getCapabilities()
      .then((data) => {
        if (active) setCaps(data);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        Failed to fetch runtime capabilities: {error}
      </div>
    );
  }

  if (!caps) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Inspecting backend runtime capabilities...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          System & Runtime Capabilities
        </h1>
        <p className="text-sm text-slate-600">
          Live inspection of installed Python packages, SQLite configuration, and optional system
          binaries.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Cpu className="h-4 w-4 text-brand-600" />
            Runtime Environment
          </h2>
          <dl className="mt-4 space-y-2 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">OS</dt>
              <dd className="font-medium text-slate-900">
                {caps.runtime.os} {caps.runtime.os_release}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Python</dt>
              <dd className="font-medium text-slate-900">{caps.runtime.python_version}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Compute Device</dt>
              <dd className="font-medium uppercase text-slate-900">{caps.runtime.device_mode}</dd>
            </div>
          </dl>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Database className="h-4 w-4 text-brand-600" />
            SQLite Storage Engine
          </h2>
          <dl className="mt-4 space-y-2 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">SQLite Version</dt>
              <dd className="font-medium text-slate-900">{caps.database.version}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Journal Mode</dt>
              <dd className="font-medium uppercase text-slate-900">{caps.database.journal_mode}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Foreign Keys / FTS5</dt>
              <dd className="font-medium text-slate-900">
                {caps.database.foreign_keys ? "ON" : "OFF"} /{" "}
                {caps.database.fts5_supported ? "FTS5 Ready" : "FTS5 Unavailable"}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <HardDrive className="h-4 w-4 text-brand-600" />
          Optional NLP Packages & System Binaries (Installed in Phases 2–4)
        </h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(caps.python_packages).map(([pkg, available]) => (
            <div
              key={pkg}
              className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-sm"
            >
              <span className="font-mono text-xs text-slate-800">{pkg}</span>
              <StatusBadge available={available} />
            </div>
          ))}
          {Object.entries(caps.system_binaries).map(([bin, available]) => (
            <div
              key={bin}
              className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-sm"
            >
              <span className="font-mono text-xs text-slate-800">{bin} (CLI)</span>
              <StatusBadge available={available} />
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
