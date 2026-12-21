import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Brain,
  CalendarClock,
  CandlestickChart,
  ClipboardList,
  Database,
  FlaskConical,
  History,
  Layers,
  LayoutDashboard,
  ListOrdered,
  type LucideIcon,
  Newspaper,
  PlugZap,
  ScrollText,
  Settings,
  Shield,
  Target,
  Wrench,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  phase?: number; // planned phase when not available yet
}

export const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Monitor",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/market", label: "Market Terminal", icon: CandlestickChart },
      { href: "/analysis", label: "AI Market Analysis", icon: Brain, phase: 3 },
      { href: "/mtf", label: "Multi-Timeframe", icon: Layers, phase: 2 },
      { href: "/calendar", label: "Economic Calendar", icon: CalendarClock, phase: 4 },
      { href: "/news", label: "News Intelligence", icon: Newspaper, phase: 4 },
    ],
  },
  {
    group: "Trading",
    items: [
      { href: "/opportunities", label: "Trade Opportunities", icon: Target, phase: 3 },
      { href: "/positions", label: "Active Positions", icon: Activity },
      { href: "/orders", label: "Pending Orders", icon: ListOrdered },
      { href: "/history", label: "Trading History", icon: History },
      { href: "/journal", label: "AI Decision Journal", icon: BookOpen, phase: 3 },
    ],
  },
  {
    group: "Strategy & Risk",
    items: [
      { href: "/strategy", label: "Strategy Builder", icon: Wrench, phase: 3 },
      { href: "/risk", label: "Risk Center", icon: Shield, phase: 5 },
      { href: "/backtesting", label: "Backtesting Lab", icon: FlaskConical, phase: 6 },
      { href: "/performance", label: "Performance", icon: BarChart3, phase: 9 },
    ],
  },
  {
    group: "System",
    items: [
      { href: "/brokers", label: "Broker Connections", icon: PlugZap },
      { href: "/data", label: "Market Data", icon: Database },
      { href: "/instruments", label: "Instruments", icon: ClipboardList },
      { href: "/notifications", label: "Notifications", icon: Bell, phase: 9 },
      { href: "/settings", label: "System Settings", icon: Settings },
      { href: "/audit", label: "Audit Logs", icon: ScrollText },
    ],
  },
];
