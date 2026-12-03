import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  BookOpen,
  BrainCircuit,
  Cpu,
  GraduationCap,
  Search,
  Sparkles,
} from "lucide-react";
import { api } from "../api/client";
import type { HealthData } from "../types/api";

export function AppShell() {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getHealth()
      .then((data) => {
        if (active) {
          setHealth(data);
          setHealthError(null);
        }
      })
      .catch((err: Error) => {
        if (active) {
          setHealthError(err.message);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
      isActive
        ? "bg-brand-50 text-brand-700"
        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
    }`;

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className="hidden w-64 flex-col border-r border-slate-200 bg-white md:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-slate-200 px-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-600 text-white">
            <GraduationCap className="h-5 w-5" />
          </div>
          <div>
            <Link to="/" className="text-base font-semibold tracking-tight text-slate-900">
              LectureLens
            </Link>
            <p className="text-[11px] font-medium text-slate-500">Local Multimodal NLP</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3" aria-label="Main navigation">
          <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Workspace
          </p>
          <NavLink to="/" end className={navLinkClass}>
            <BookOpen className="h-4 w-4" />
            Courses & Lectures
          </NavLink>
          <NavLink to="/system" className={navLinkClass}>
            <Cpu className="h-4 w-4" />
            System & Capabilities
          </NavLink>

          <p className="px-3 pb-1 pt-5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Upcoming Phases
          </p>
          <div className="space-y-1 opacity-60">
            <div className="flex items-center justify-between rounded-lg px-3 py-2 text-sm text-slate-500">
              <span className="flex items-center gap-3">
                <BrainCircuit className="h-4 w-4" />
                Concept Graph
              </span>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold">
                P3
              </span>
            </div>
            <div className="flex items-center justify-between rounded-lg px-3 py-2 text-sm text-slate-500">
              <span className="flex items-center gap-3">
                <Search className="h-4 w-4" />
                Semantic Search
              </span>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold">
                P4
              </span>
            </div>
            <div className="flex items-center justify-between rounded-lg px-3 py-2 text-sm text-slate-500">
              <span className="flex items-center gap-3">
                <Sparkles className="h-4 w-4" />
                Knowledge Gaps
              </span>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold">
                P5
              </span>
            </div>
          </div>
        </nav>

        <div className="border-t border-slate-200 p-4">
          <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
            <div className="flex items-center justify-between font-medium text-slate-800">
              <span>Phase 2 Ingestion</span>
              <span className="rounded-full bg-brand-100 px-2 py-0.5 text-[10px] font-semibold text-brand-700">
                Active
              </span>
            </div>
            <p className="mt-1 text-[11px] text-slate-500">
              Multimodal upload, background jobs, OCR warnings & provenance viewer.
            </p>
          </div>
        </div>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-6">
          <div className="flex items-center gap-3 md:hidden">
            <GraduationCap className="h-5 w-5 text-brand-600" />
            <Link to="/" className="font-semibold text-slate-900">
              LectureLens
            </Link>
          </div>
          <div className="hidden text-sm text-slate-500 md:block">
            Multimodal Lecture Understanding & Personalized Knowledge Gap Detection
          </div>

          <div className="flex items-center gap-3">
            <Link
              to="/system"
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
                health
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : healthError
                  ? "border-rose-200 bg-rose-50 text-rose-700"
                  : "border-slate-200 bg-slate-50 text-slate-600"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              {health
                ? `Backend Online • FTS5 ${health.fts5_supported ? "Ready" : "Off"}`
                : healthError
                ? "Backend Offline"
                : "Checking Backend..."}
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
