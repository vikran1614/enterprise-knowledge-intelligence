import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ShieldCheck, Lock } from "lucide-react";
import { useAuth } from "../lib/auth";

const DEMO_ACCOUNTS = [
  { label: "Admin", email: "admin@demo.com", desc: "Full access + Audit + Restricted" },
  { label: "Manager", email: "manager@demo.com", desc: "Confidential Finance + Approvals" },
  { label: "Employee", email: "employee@demo.com", desc: "Internal + Engineering" },
  { label: "Guest", email: "guest@demo.com", desc: "Public documents only" },
];

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("admin@demo.com");
  const [password, setPassword] = useState("DemoPass123!");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      navigate("/");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-100 via-indigo-50 to-slate-200 dark:from-slate-950 dark:via-slate-900 dark:to-indigo-950 p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-600 text-white shadow-lg">
            <ShieldCheck className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight">Enterprise Knowledge Intelligence</h1>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Permission-Aware, Evidence-Verified RAG Platform
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card p-6 space-y-4">
          <h2 className="text-lg font-semibold flex items-center gap-2">
            <Lock className="h-4 w-4 text-indigo-600" /> Sign In
          </h2>
          {error && (
            <div className="rounded-lg bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-800 p-3 text-xs text-rose-700 dark:text-rose-300">
              {error}
            </div>
          )}
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="input-field"
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input-field"
              required
            />
          </div>
          <button type="submit" disabled={submitting} className="btn-primary w-full">
            {submitting ? "Signing in..." : "Sign In"}
          </button>
          <p className="text-center text-xs text-slate-500">
            New employee?{" "}
            <Link to="/register" className="font-medium text-indigo-600 hover:underline">
              Create an account
            </Link>
          </p>
        </form>

        <div className="card p-4 space-y-2">
          <div className="text-xs font-semibold text-slate-600 dark:text-slate-400">
            Quick Demo Accounts (Password: <code className="rounded bg-slate-100 dark:bg-slate-800 px-1">DemoPass123!</code>)
          </div>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                onClick={() => {
                  setEmail(acc.email);
                  setPassword("DemoPass123!");
                }}
                className="rounded-lg border border-slate-200 dark:border-slate-700 p-2 text-left hover:border-indigo-400 hover:bg-indigo-50/50 dark:hover:bg-indigo-950/30 transition"
              >
                <div className="text-xs font-semibold">{acc.label}</div>
                <div className="text-[11px] text-slate-500 leading-tight">{acc.desc}</div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
