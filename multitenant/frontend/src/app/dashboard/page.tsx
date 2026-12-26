"use client";

import { useQuery } from "@tanstack/react-query";
import { dashboardService } from "@/lib/services";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import { Server, Globe, MapPin, Users, AlertTriangle, CheckCircle, XCircle, HelpCircle, Network, Cable } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell, LineChart, Line } from "recharts";
import { format } from "date-fns";
import { useWebSocket } from "@/lib/use-websocket";
import { useTranslation } from "@/i18n/i18n-provider";

const COLORS = ["#22c55e", "#3b82f6", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#06b6d4", "#84cc16"];

export default function DashboardPage() {
  useWebSocket(["dashboard"]);
  const { t } = useTranslation();

  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ["dashboard", "stats"],
    queryFn: dashboardService.getStats,
    staleTime: 60000,
    retry: 1,
  });

  const { data: devicesByLocation } = useQuery({
    queryKey: ["dashboard", "devices-by-location"],
    queryFn: dashboardService.getDevicesByLocation,
    staleTime: 60000,
    retry: 1,
  });

  const { data: devicesByType } = useQuery({
    queryKey: ["dashboard", "devices-by-type"],
    queryFn: dashboardService.getDevicesByType,
    staleTime: 60000,
    retry: 1,
  });

  const { data: subnetUsage } = useQuery({
    queryKey: ["dashboard", "subnet-usage"],
    queryFn: dashboardService.getSubnetUsage,
    staleTime: 60000,
    retry: 1,
  });

  const { data: deviceStatus } = useQuery({
    queryKey: ["dashboard", "device-status"],
    queryFn: () => dashboardService.getDeviceStatus(10),
    staleTime: 60000,
    retry: 1,
  });

  const { data: recentActivity } = useQuery({
    queryKey: ["dashboard", "recent-activity"],
    queryFn: () => dashboardService.getRecentActivity(8),
    staleTime: 60000,
    retry: 1,
  });

  const { data: alertsSummary } = useQuery({
    queryKey: ["dashboard", "alerts-summary"],
    queryFn: () => dashboardService.getAlertsSummary(5),
    staleTime: 60000,
    retry: 1,
  });

  const { data: availabilityHistory } = useQuery({
    queryKey: ["dashboard", "availability-history"],
    queryFn: () => dashboardService.getAvailabilityHistory(7),
    staleTime: 60000,
    retry: 1,
  });

  if (statsLoading) {
    return (
      <div className="container mx-auto py-6 px-4">
        <div className="flex items-center justify-center h-64">
          <div className="text-muted-foreground">{t("common.loading")}</div>
        </div>
      </div>
    );
  }

  const statusData = [
    { name: t("dashboard.online"), value: stats?.devices_online || 0, color: "#22c55e" },
    { name: t("dashboard.offline"), value: stats?.devices_offline || 0, color: "#ef4444" },
    { name: t("dashboard.unknown"), value: stats?.devices_unknown || 0, color: "#6b7280" },
  ].filter(d => d.value > 0);

  return (
    <div className="container mx-auto py-6 px-4">
      <div className="mb-6">
        <h1 className="text-3xl font-bold">{t("dashboard.title")}</h1>
        <p className="text-muted-foreground">{t("dashboard.subtitle")}</p>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4 mb-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.devices")}</CardTitle>
            <Server className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_devices || 0}</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.subnets")}</CardTitle>
            <Globe className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_subnets || 0}</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.locations")}</CardTitle>
            <MapPin className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_locations || 0}</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.switches")}</CardTitle>
            <Network className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_switches || 0}</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.vlans")}</CardTitle>
            <Cable className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_vlans || 0}</div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">{t("dashboard.users")}</CardTitle>
            <Users className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{stats?.total_users || 0}</div>
          </CardContent>
        </Card>
      </div>

      {/* Status Overview */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
        <Card className="border-l-4 border-l-green-500">
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <CheckCircle className="h-8 w-8 text-green-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("dashboard.online")}</p>
                <p className="text-2xl font-bold">{stats?.devices_online || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-l-4 border-l-red-500">
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <XCircle className="h-8 w-8 text-red-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("dashboard.offline")}</p>
                <p className="text-2xl font-bold">{stats?.devices_offline || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-l-4 border-l-gray-500">
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <HelpCircle className="h-8 w-8 text-gray-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("dashboard.unknown")}</p>
                <p className="text-2xl font-bold">{stats?.devices_unknown || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-l-4 border-l-yellow-500">
          <CardContent className="pt-4">
            <div className="flex items-center gap-3">
              <AlertTriangle className="h-8 w-8 text-yellow-500" />
              <div>
                <p className="text-sm text-muted-foreground">{t("dashboard.activeAlerts")}</p>
                <p className="text-2xl font-bold">{stats?.active_alerts || 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Devices by Location */}
        <Card>
          <CardHeader>
            <CardTitle>{t("dashboard.devicesByLocation")}</CardTitle>
            <CardDescription>{t("dashboard.devicesByLocationDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-[300px]">
              {devicesByLocation && devicesByLocation.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={devicesByLocation}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="location_name" tick={{ fontSize: 12 }} />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="count" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex items-center justify-center h-full text-muted-foreground">
                  {t("common.noData")}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Devices by Type */}
        <Card>
          <CardHeader>
            <CardTitle>{t("dashboard.devicesByType")}</CardTitle>
            <CardDescription>{t("dashboard.devicesByTypeDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-[300px]">
              {devicesByType && devicesByType.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={devicesByType}
                      dataKey="count"
                      nameKey="type_name"
                      cx="50%"
                      cy="50%"
                      outerRadius={100}
                      label={({ name, value }) => `${name}: ${value}`}
                    >
                      {devicesByType.map((_, index) => (
                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex items-center justify-center h-full text-muted-foreground">
                  {t("common.noData")}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Availability History */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>{t("dashboard.availabilityHistory")}</CardTitle>
          <CardDescription>{t("dashboard.availabilityHistoryDesc")}</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-[200px]">
            {availabilityHistory && availabilityHistory.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={[...availabilityHistory].reverse()}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                  <YAxis domain={[0, 100]} />
                  <Tooltip formatter={(value) => [`${value}%`, t("dashboard.availability")]} />
                  <Line type="monotone" dataKey="online_percentage" stroke="#22c55e" strokeWidth={2} dot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex items-center justify-center h-full text-muted-foreground">
                {t("common.noData")}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Bottom Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Subnet Usage */}
        <Card>
          <CardHeader>
            <CardTitle>{t("dashboard.subnetUsage")}</CardTitle>
            <CardDescription>{t("dashboard.subnetUsageDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-4 max-h-[300px] overflow-y-auto">
              {subnetUsage && subnetUsage.length > 0 ? (
                subnetUsage.map((subnet) => (
                  <div key={subnet.subnet_id} className="space-y-1">
                    <div className="flex justify-between text-sm">
                      <span className="font-medium truncate">{subnet.subnet_name}</span>
                      <span className="text-muted-foreground">
                        {subnet.current_devices}/{subnet.max_devices}
                      </span>
                    </div>
                    <Progress
                      value={subnet.usage_percentage}
                      className={`h-2 ${subnet.usage_percentage > 80 ? '[&>div]:bg-red-500' : subnet.usage_percentage > 60 ? '[&>div]:bg-yellow-500' : ''}`}
                    />
                  </div>
                ))
              ) : (
                <div className="text-center text-muted-foreground py-4">
                  {t("dashboard.noSubnets")}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Recent Activity */}
        <Card>
          <CardHeader>
            <CardTitle>{t("dashboard.recentActivity")}</CardTitle>
            <CardDescription>{t("dashboard.recentActivityDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-3 max-h-[300px] overflow-y-auto">
              {recentActivity && recentActivity.length > 0 ? (
                recentActivity.map((activity) => (
                  <div key={activity.id} className="flex items-start gap-3 text-sm">
                    <div className="flex-1 min-w-0">
                      <p className="font-medium truncate">
                        {activity.action} - {activity.resource_type}
                      </p>
                      <p className="text-muted-foreground truncate">
                        {activity.resource_name || "N/A"} {t("common.by")} {activity.username || t("common.system")}
                      </p>
                    </div>
                    <span className="text-xs text-muted-foreground whitespace-nowrap">
                      {format(new Date(activity.created_at), "HH:mm")}
                    </span>
                  </div>
                ))
              ) : (
                <div className="text-center text-muted-foreground py-4">
                  {t("dashboard.noRecentActivity")}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Alerts */}
        <Card>
          <CardHeader>
            <CardTitle>{t("dashboard.recentAlerts")}</CardTitle>
            <CardDescription>{t("dashboard.recentAlertsDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-3 max-h-[300px] overflow-y-auto">
              {alertsSummary && alertsSummary.length > 0 ? (
                alertsSummary.map((alert) => (
                  <div key={alert.id} className="flex items-start gap-3 text-sm p-2 rounded border">
                    <Badge
                      variant={alert.severity === "critical" ? "destructive" : alert.severity === "warning" ? "default" : "secondary"}
                    >
                      {alert.severity}
                    </Badge>
                    <div className="flex-1 min-w-0">
                      <p className="font-medium truncate">{alert.title}</p>
                      <p className="text-muted-foreground text-xs">
                        {[alert.device_name, alert.ip_address].filter(Boolean).join(" - ")}
                      </p>
                    </div>
                    <Badge variant={alert.status === "active" ? "destructive" : alert.status === "acknowledged" ? "default" : "secondary"}>
                      {alert.status}
                    </Badge>
                  </div>
                ))
              ) : (
                <div className="text-center text-muted-foreground py-4">
                  {t("dashboard.noRecentAlerts")}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
