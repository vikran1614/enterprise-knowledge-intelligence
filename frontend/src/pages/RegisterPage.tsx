import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { UserPlus } from "lucide-react";
import { useAuth } from "../lib/auth";
import type { Department } from "../types";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [department, setDepartment] = useState<Department>("Engineering");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await register(email, fullName, password, department);
      navigate("/");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-100 via-indigo-50 to-slate-200 dark:from-slate-950 dark:via-slate-900 dark:to-indigo-950 p-4">
      <form onSubmit={handleSubmit} className="card w-full max-w-md p-6 space-y-4">
        <div className="flex items-center gap-2">
          <UserPlus className="h-5 w-5 text-indigo-600" />
          <h1 className="text-xl font-bold">Create Employee Account</h1>
        </div>
        {error && (
          <div className="rounded-lg bg-rose-50 dark:bg-rose-950/50 border border-rose-200 p-3 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}
        <div>
          <label className="mb-1 block text-xs font-medium">Full Name</label>
          <input className="input-field" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium">Email</label>
          <input className="input-field" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium">Department</label>
          <select className="input-field" value={department} onChange={(e) => setDepartment(e.target.value as Department)}>
            {["Engineering", "HR", "Finance", "Legal", "General"].map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium">Password (min 8 chars)</label>
          <input className="input-field" type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading ? "Creating account..." : "Register"}
        </button>
        <p className="text-center text-xs text-slate-500">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-indigo-600 hover:underline">Sign In</Link>
        </p>
      </form>
    </div>
  );
}
