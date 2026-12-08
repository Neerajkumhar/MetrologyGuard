"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ShieldCheck, ScanLine, Database, LayoutDashboard, Settings, LogOut } from "lucide-react";
import { useAuth } from "@/lib/auth";

export function Navbar() {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  if (!user || pathname === "/login") return null;

  const links = [
    { href: "/", label: "Dashboard", icon: LayoutDashboard },
    { href: "/scan", label: "New Scan", icon: ScanLine },
    { href: "/repository", label: "Repository", icon: Database },
  ];
  if (user.role === "admin") {
    links.push({ href: "/admin", label: "Admin", icon: Settings });
  }

  return (
    <header className="sticky top-0 z-30 bg-slate-900 text-white border-b border-slate-800">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2 font-bold text-lg tracking-tight">
            <ShieldCheck className="w-6 h-6 text-emerald-400" />
            <span>CompliLens</span>
            <span className="hidden sm:inline text-xs font-normal text-slate-400 border border-slate-700 px-2 py-0.5 rounded">
              SIH26034
            </span>
          </Link>
          <nav className="flex items-center gap-1 sm:gap-2">
            {links.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium transition ${
                    active ? "bg-emerald-600 text-white" : "text-slate-300 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span className="hidden md:inline">{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-3 text-sm">
          <div className="hidden sm:block text-right">
            <div className="font-medium leading-tight">{user.name}</div>
            <div className="text-xs text-slate-400">
              {user.role.toUpperCase()} • {user.badge_id}
            </div>
          </div>
          <button
            onClick={logout}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Logout</span>
          </button>
        </div>
      </div>
    </header>
  );
}
