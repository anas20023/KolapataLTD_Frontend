import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Bot,
  CheckSquare,
  FileSearch,
  FlaskConical,
  GitCommitHorizontal,
  LayoutDashboard,
  Network,
  PlayCircle,
  ScrollText,
  Server,
  Settings,
  ShieldAlert,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  section: "operations" | "governance" | "system";
}

export const CONSOLE_NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, section: "operations" },
  { href: "/autonomous", label: "Autonomous 1/m", icon: PlayCircle, section: "operations" },
  { href: "/incidents", label: "Incidents", icon: ShieldAlert, section: "operations" },
  { href: "/services", label: "Services & SLO", icon: Activity, section: "operations" },
  { href: "/topology", label: "Topology", icon: Network, section: "operations" },
  { href: "/evidence", label: "Evidence", icon: FileSearch, section: "operations" },
  { href: "/changes", label: "Changes", icon: GitCommitHorizontal, section: "governance" },
  { href: "/approvals", label: "Approvals", icon: CheckSquare, section: "governance" },
  { href: "/agent", label: "Agent Runs", icon: Bot, section: "governance" },
  { href: "/audit", label: "Audit Trail", icon: ScrollText, section: "governance" },
  { href: "/scenarios", label: "Scenarios", icon: FlaskConical, section: "system" },
  { href: "/platform", label: "Platform", icon: Server, section: "system" },
  { href: "/settings", label: "Settings", icon: Settings, section: "system" },
];
