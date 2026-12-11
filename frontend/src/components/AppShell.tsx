"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Clapperboard,
  Film,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Menu,
  PlusCircle,
  Send,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { useAuth } from "./AuthContext";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/clip-maker", label: "YouTube Clip Maker", icon: Clapperboard },
  { href: "/clips", label: "Generated Clips", icon: Film },
  { href: "/projects", label: "My Projects", icon: FolderKanban },
  { href: "/publishing", label: "Publishing Tracker", icon: Send },
  { href: "/settings", label: "Settings & Backups", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  if (loading || !user) {
    return (
      <div className="min-h-screen bg-[#0B1020] flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-[#6366F1]/20 border border-[#6366F1]/40 flex items-center justify-center animate-pulse">
            <Clapperboard className="w-5 h-5 text-[#6366F1]" />
          </div>
          <p className="text-sm text-[#94A3B8]">Verifying administrator session...</p>
        </div>
      </div>
    );
  }

  const handleLogout = async () => {
    await logout();
    router.replace("/login");
  };

  const sidebarContent = (
    <div className="flex flex-col h-full bg-[#111827] border-r border-slate-800/80">
      <div className="px-5 py-5 border-b border-slate-800/80 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-3" onClick={() => setMobileOpen(false)}>
          <div className="w-9 h-9 rounded-xl bg-[#6366F1] flex items-center justify-center shadow-lg shadow-indigo-500/25">
            <Clapperboard className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-wide text-[#F8FAFC]">AI CLIP STUDIO</div>
            <div className="text-[11px] text-[#94A3B8]">Permanent Clip Engine</div>
          </div>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1.5 rounded-lg text-[#94A3B8] hover:text-white hover:bg-slate-800"
          aria-label="Close menu"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <div className="px-4 pt-4 pb-2">
        <Link
          href="/clip-maker"
          onClick={() => setMobileOpen(false)}
          className="btn-primary w-full py-2.5 px-3 flex items-center justify-center gap-2 text-sm shadow-md shadow-indigo-600/20"
        >
          <PlusCircle className="w-4 h-4" />
          New Clip Project
        </Link>
      </div>

      <nav className="flex-1 px-3 py-3 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-colors ${
                active
                  ? "bg-[#6366F1]/15 text-[#F8FAFC] border border-[#6366F1]/30"
                  : "text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-slate-800/60 border border-transparent"
              }`}
            >
              <Icon className={`w-4 h-4 ${active ? "text-[#6366F1]" : "text-[#94A3B8]"}`} />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="p-4 border-t border-slate-800/80 space-y-3">
        <div className="px-3 py-2 rounded-xl bg-[#0B1020]/70 border border-slate-800 flex items-center gap-2.5">
          <ShieldCheck className="w-4 h-4 text-[#22C55E] shrink-0" />
          <div className="min-w-0">
            <div className="text-xs font-semibold text-[#F8FAFC] truncate">{user.username}</div>
            <div className="text-[11px] text-[#94A3B8] uppercase tracking-wider">{user.role}</div>
          </div>
        </div>
        <button
          onClick={handleLogout}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-[#94A3B8] hover:text-rose-300 hover:bg-rose-500/10 border border-slate-800 transition-colors cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
          Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#0B1020] text-[#F8FAFC] flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative w-72 max-w-[85vw] h-full z-10">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 bg-[#0B1020]/85 backdrop-blur-md border-b border-slate-800/80 px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                className="lg:hidden p-2 rounded-lg bg-[#172033] border border-slate-700/60 text-[#F8FAFC]"
                aria-label="Open navigation"
              >
                <Menu className="w-5 h-5" />
              </button>
              <div className="min-w-0">
                <h1 className="text-lg sm:text-xl font-bold text-[#F8FAFC] truncate">{title}</h1>
                {subtitle && <p className="text-xs sm:text-sm text-[#94A3B8] truncate">{subtitle}</p>}
              </div>
            </div>
            {actions && <div className="flex items-center gap-2.5 flex-wrap">{actions}</div>}
          </div>
        </header>

        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-[1600px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
