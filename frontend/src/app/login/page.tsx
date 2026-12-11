"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, CheckCircle2, Clapperboard, KeyRound, Lock, User } from "lucide-react";
import { apiFetch, ApiError, setAccessToken, setCsrfToken } from "@/lib/api";
import { useAuth } from "@/components/AuthContext";

export default function LoginPage() {
  const router = useRouter();
  const { user, loading, refreshUser } = useAuth();

  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && user) {
      router.replace("/");
    }
  }, [loading, user, router]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      const data = await apiFetch<{ csrf_token?: string; access_token?: string }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      if (data.csrf_token) setCsrfToken(data.csrf_token);
      if (data.access_token) setAccessToken(data.access_token);
      await refreshUser();
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      const res = await apiFetch<{ message: string }>("/api/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ identifier }),
      });
      setInfo(res.message);
      setMode("reset");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to initiate recovery.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      const res = await apiFetch<{ message: string }>("/api/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({
          username: username || identifier,
          reset_token: resetToken,
          new_password: newPassword,
        }),
      });
      setInfo(res.message);
      setPassword("");
      setResetToken("");
      setNewPassword("");
      setMode("login");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to reset password.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B1020] flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="w-14 h-14 mx-auto rounded-2xl bg-[#6366F1] flex items-center justify-center shadow-xl shadow-indigo-600/30">
            <Clapperboard className="w-7 h-7 text-white" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-[#F8FAFC]">AI CLIP STUDIO</h1>
          <p className="text-sm text-[#94A3B8]">
            Administrator Portal — Authorized Video Clipping & Permanent Library
          </p>
        </div>

        <div className="card-surface p-6 sm:p-8 shadow-2xl">
          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-xs flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
              <span>{error}</span>
            </div>
          )}
          {info && (
            <div className="mb-4 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-xs flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-[#22C55E]" />
              <span>{info}</span>
            </div>
          )}

          {mode === "login" && (
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">Username</label>
                <div className="relative">
                  <User className="w-4 h-4 text-[#94A3B8] absolute left-3.5 top-3" />
                  <input
                    type="text"
                    required
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="Enter administrator username"
                    className="input-dark w-full pl-10 pr-3.5 py-2.5 text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">Password</label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#94A3B8] absolute left-3.5 top-3" />
                  <input
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    className="input-dark w-full pl-10 pr-3.5 py-2.5 text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="btn-primary w-full py-2.5 text-sm cursor-pointer"
              >
                {submitting ? "Signing in..." : "Sign In to Dashboard"}
              </button>

              <div className="flex items-center justify-between pt-2 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    setInfo(null);
                    setMode("forgot");
                  }}
                  className="text-[#94A3B8] hover:text-[#6366F1] transition-colors cursor-pointer"
                >
                  Forgot password?
                </button>
                <span className="text-slate-500">Rate-limited & CSRF protected</span>
              </div>
            </form>
          )}

          {mode === "forgot" && (
            <form onSubmit={handleForgot} className="space-y-4">
              <div className="text-sm font-semibold text-[#F8FAFC]">Password Recovery</div>
              <p className="text-xs text-[#94A3B8]">
                Enter your administrator username or email to issue a time-limited recovery token to the server recovery log.
              </p>
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">Username or Email</label>
                <input
                  type="text"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="admin or admin@aiclipstudio.local"
                  className="input-dark w-full px-3.5 py-2.5 text-sm"
                />
              </div>
              <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5 text-sm cursor-pointer">
                {submitting ? "Issuing token..." : "Request Recovery Token"}
              </button>
              <div className="flex justify-between text-xs pt-1">
                <button
                  type="button"
                  onClick={() => setMode("login")}
                  className="text-[#94A3B8] hover:text-white cursor-pointer"
                >
                  Back to sign in
                </button>
                <button
                  type="button"
                  onClick={() => setMode("reset")}
                  className="text-[#6366F1] hover:underline cursor-pointer"
                >
                  Already have a token?
                </button>
              </div>
            </form>
          )}

          {mode === "reset" && (
            <form onSubmit={handleReset} className="space-y-4">
              <div className="text-sm font-semibold text-[#F8FAFC] flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-[#6366F1]" />
                Apply Recovery Token
              </div>
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">Username</label>
                <input
                  type="text"
                  required
                  value={username || identifier}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                  className="input-dark w-full px-3.5 py-2.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">Recovery Token</label>
                <input
                  type="text"
                  required
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                  placeholder="Paste recovery token"
                  className="input-dark w-full px-3.5 py-2.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">New Password (min 8 chars)</label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="New strong password"
                  className="input-dark w-full px-3.5 py-2.5 text-sm"
                />
              </div>
              <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5 text-sm cursor-pointer">
                {submitting ? "Updating..." : "Reset Password"}
              </button>
              <button
                type="button"
                onClick={() => setMode("login")}
                className="text-xs text-[#94A3B8] hover:text-white cursor-pointer"
              >
                Back to sign in
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
