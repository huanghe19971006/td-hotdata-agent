import type React from "react";
import { Link, useLocation } from "wouter";
import { Sparkles } from "lucide-react";
import { apiBase } from "../apis/api";
import { NAV_ITEMS } from "../constants/app";

export function AppLayout({ children }: { children: React.ReactNode }) {
  const [location] = useLocation();
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={19} /></div>
          <div>
            <div className="brand-title">热点素材生成工具</div>
            <div className="brand-subtitle">td-hotdata-agent</div>
          </div>
        </div>
        <nav className="nav">
          <div className="nav-section-label">工作台</div>
          {NAV_ITEMS.map(({ path, icon: Icon, label }) => (
            <Link key={path} href={path} className={`nav-item${location === path ? " active" : ""}`}>
              <Icon size={16} className="nav-icon" />
              {label}
            </Link>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div><span className="status-dot" />服务运行中</div>
          <div style={{ marginTop: 2 }}>API: {apiBase || "同源"}</div>
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  );
}
