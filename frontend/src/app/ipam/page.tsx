"use client";

import { useState, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { subnetService, deviceService, assetTypeService, networkLevelService, locationService, sectorService, instalacionService } from "@/lib/services";
import { IPAMEntry, IPAMResponse, Subnet } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import {
  Grid3X3,
  Search,
  ExternalLink,
  RefreshCw,
  Radar,
  Circle,
  Wifi,
  WifiOff,
  Plus,
} from "lucide-react";
import Link from "next/link";
import { useTranslation } from "@/i18n/i18n-provider";

type FilterMode = "all" | "free" | "used" | "online" | "offline";

export default function IPAMPage() {
  const [selectedSubnetId, setSelectedSubnetId] = useState<string>("");
  const [filter, setFilter] = useState<FilterMode>("all");
  const [searchIP, setSearchIP] = useState("");
  const [pingData, setPingData] = useState<IPAMResponse | null>(null);
  const [createForIP, setCreateForIP] = useState<string | null>(null);
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const selectedSubnet = useMemo(() => {
    return subnets?.find((s) => String(s.id) === selectedSubnetId) || null;
  }, [subnets, selectedSubnetId]);

  const { data: ipam, isLoading: ipamLoading, refetch } = useQuery({
    queryKey: ["ipam", selectedSubnetId],
    queryFn: () => subnetService.getIPAM(Number(selectedSubnetId)),
    enabled: !!selectedSubnetId,
  });

  const pingMutation = useMutation({
    mutationFn: () => subnetService.pingIPAM(Number(selectedSubnetId)),
    onSuccess: (data) => {
      setPingData(data);
    },
  });

  const handleSubnetChange = (value: string) => {
    setSelectedSubnetId(value);
    setPingData(null);
  };

  // Merge ping data into IPAM entries
  const mergedEntries = useMemo(() => {
    if (!ipam) return [];
    if (!pingData) return ipam.entries;

    const pingMap = new Map<string, IPAMEntry>();
    for (const entry of pingData.entries) {
      pingMap.set(entry.ip, entry);
    }

    return ipam.entries.map((entry) => {
      const pinged = pingMap.get(entry.ip);
      if (pinged) {
        return { ...entry, online: pinged.online, latency_ms: pinged.latency_ms };
      }
      return entry;
    });
  }, [ipam, pingData]);

  const filteredEntries = useMemo(() => {
    let entries = mergedEntries;

    if (filter === "free") {
      entries = entries.filter((e) => e.status === "free");
    } else if (filter === "used") {
      entries = entries.filter((e) => e.status === "used" || e.status === "gateway");
    } else if (filter === "online") {
      entries = entries.filter((e) => e.online === true);
    } else if (filter === "offline") {
      entries = entries.filter((e) => e.online === false);
    }

    if (searchIP.trim()) {
      entries = entries.filter((e) => e.ip.includes(searchIP.trim()));
    }

    return entries;
  }, [mergedEntries, filter, searchIP]);

  const pingStats = useMemo(() => {
    if (!pingData) return null;
    const hosts = pingData.entries.filter((e) => e.status !== "network" && e.status !== "broadcast");
    const onlineCount = hosts.filter((e) => e.online === true).length;
    const offlineCount = hosts.filter((e) => e.online === false).length;
    return { onlineCount, offlineCount };
  }, [pingData]);

  const statusColor = (entry: IPAMEntry) => {
    const base = (() => {
      switch (entry.status) {
        case "free": return "bg-green-500";
        case "used": return "bg-red-500";
        case "gateway": return "bg-yellow-500";
        case "network": return "bg-gray-400";
        case "broadcast": return "bg-gray-400";
        default: return "bg-gray-300";
      }
    })();

    if (entry.online === true) {
      return `${base} ring-2 ring-green-400 ring-offset-1`;
    } else if (entry.online === false) {
      return `${base} ring-2 ring-gray-400 ring-offset-1 opacity-60`;
    }
    return base;
  };

  const statusLabel = (status: IPAMEntry["status"]) => {
    switch (status) {
      case "free": return t("ipam.freeStatus");
      case "used": return t("ipam.usedStatus");
      case "gateway": return t("ipam.gatewayStatus");
      case "network": return "Red";
      case "broadcast": return "Broadcast";
      default: return status;
    }
  };

  const handleFreeIPClick = (ip: string) => {
    setCreateForIP(ip);
  };

  const handleDeviceCreated = () => {
    setCreateForIP(null);
    refetch();
    queryClient.invalidateQueries({ queryKey: ["devices"] });
  };

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <div className="flex items-center gap-3 mb-6">
          <Grid3X3 className="h-8 w-8" />
          <h1 className="text-3xl font-bold">{t("ipam.title")}</h1>
        </div>

        {/* Subnet selector */}
        <Card className="mb-6">
          <CardContent className="pt-6">
            <div className="flex flex-wrap gap-4 items-end">
              <div className="flex-1 min-w-[250px]">
                <label className="text-sm font-medium mb-2 block">{t("ipam.selectSubnet")}</label>
                <Select value={selectedSubnetId} onValueChange={handleSubnetChange}>
                  <SelectTrigger>
                    <SelectValue placeholder={t("ipam.selectSubnetPlaceholder")} />
                  </SelectTrigger>
                  <SelectContent>
                    {subnets?.map((s) => (
                      <SelectItem key={s.id} value={String(s.id)}>
                        {s.name} ({s.subnet})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="flex gap-2 flex-wrap">
                <Button
                  variant={filter === "all" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setFilter("all")}
                >
                  {t("ipam.all")}
                </Button>
                <Button
                  variant={filter === "free" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setFilter("free")}
                >
                  <Wifi className="h-4 w-4 mr-1" />
                  {t("ipam.free")}
                </Button>
                <Button
                  variant={filter === "used" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setFilter("used")}
                >
                  <WifiOff className="h-4 w-4 mr-1" />
                  {t("ipam.used")}
                </Button>
                {pingData && (
                  <>
                    <Button
                      variant={filter === "online" ? "default" : "outline"}
                      size="sm"
                      onClick={() => setFilter("online")}
                      className="text-green-600 border-green-300"
                    >
                      <Circle className="h-3 w-3 mr-1 fill-green-500 text-green-500" />
                      {t("ipam.filterOnline")}
                    </Button>
                    <Button
                      variant={filter === "offline" ? "default" : "outline"}
                      size="sm"
                      onClick={() => setFilter("offline")}
                      className="text-gray-600 border-gray-300"
                    >
                      <Circle className="h-3 w-3 mr-1 fill-gray-400 text-gray-400" />
                      {t("ipam.filterOffline")}
                    </Button>
                  </>
                )}
              </div>

              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  placeholder={t("ipam.searchIp")}
                  value={searchIP}
                  onChange={(e) => setSearchIP(e.target.value)}
                  className="pl-9 w-[200px]"
                />
              </div>

              {selectedSubnetId && (
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => refetch()}>
                    <RefreshCw className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => pingMutation.mutate()}
                    disabled={pingMutation.isPending}
                    className="gap-1"
                  >
                    <Radar className={`h-4 w-4 ${pingMutation.isPending ? "animate-spin" : ""}`} />
                    {pingMutation.isPending ? t("ipam.pinging") : t("ipam.pingSubnet")}
                  </Button>
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Stats */}
        {ipam && (
          <>
            <div className={`grid grid-cols-2 gap-4 mb-6 ${pingStats ? "md:grid-cols-7" : "md:grid-cols-5"}`}>
              <Card>
                <CardContent className="pt-4 pb-4 text-center">
                  <div className="text-2xl font-bold">{ipam.total_ips}</div>
                  <div className="text-sm text-muted-foreground">{t("ipam.totalIps")}</div>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4 text-center">
                  <div className="text-2xl font-bold text-red-600">{ipam.used_ips}</div>
                  <div className="text-sm text-muted-foreground">{t("ipam.usedIps")}</div>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4 text-center">
                  <div className="text-2xl font-bold text-green-600">{ipam.free_ips}</div>
                  <div className="text-sm text-muted-foreground">{t("ipam.freeIps")}</div>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4 text-center">
                  <div className="text-2xl font-bold">{ipam.usage_percentage}%</div>
                  <div className="text-sm text-muted-foreground">{t("ipam.usage")}</div>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4">
                  <div className="text-sm font-medium mb-2">{t("ipam.occupation")}</div>
                  <Progress value={ipam.usage_percentage} />
                </CardContent>
              </Card>
              {pingStats && (
                <>
                  <Card>
                    <CardContent className="pt-4 pb-4 text-center">
                      <div className="text-2xl font-bold text-green-600">{pingStats.onlineCount}</div>
                      <div className="text-sm text-muted-foreground">{t("ipam.onlineCount")}</div>
                    </CardContent>
                  </Card>
                  <Card>
                    <CardContent className="pt-4 pb-4 text-center">
                      <div className="text-2xl font-bold text-gray-500">{pingStats.offlineCount}</div>
                      <div className="text-sm text-muted-foreground">{t("ipam.offlineCount")}</div>
                    </CardContent>
                  </Card>
                </>
              )}
            </div>

            {/* Legend */}
            <div className="flex gap-4 mb-4 text-sm flex-wrap">
              <div className="flex items-center gap-1.5">
                <div className="w-4 h-4 rounded bg-green-500" /> {t("ipam.freeStatus")}
              </div>
              <div className="flex items-center gap-1.5">
                <div className="w-4 h-4 rounded bg-red-500" /> {t("ipam.usedStatus")}
              </div>
              <div className="flex items-center gap-1.5">
                <div className="w-4 h-4 rounded bg-yellow-500" /> {t("ipam.gatewayStatus")}
              </div>
              <div className="flex items-center gap-1.5">
                <div className="w-4 h-4 rounded bg-gray-400" /> {t("ipam.networkBroadcast")}
              </div>
              {pingData && (
                <>
                  <div className="flex items-center gap-1.5">
                    <div className="w-4 h-4 rounded bg-gray-300 ring-2 ring-green-400 ring-offset-1" /> {t("ipam.online")}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <div className="w-4 h-4 rounded bg-gray-300 ring-2 ring-gray-400 ring-offset-1 opacity-60" /> {t("ipam.offline")}
                  </div>
                </>
              )}
            </div>

            {/* IP Grid */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center justify-between">
                  <span>
                    {t("ipam.ipMap")} - {ipam.subnet_name} ({ipam.subnet_cidr})
                  </span>
                  <Badge variant="outline">{filteredEntries.length} {t("ipam.ips")}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent>
                {filteredEntries.length > 1024 ? (
                  <div className="text-center py-8 text-muted-foreground">
                    <p className="mb-2">{t("ipam.tooManyIps", { count: String(filteredEntries.length) })}</p>
                    <IPTable entries={filteredEntries} hasPingData={!!pingData} onFreeIPClick={handleFreeIPClick} />
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-1">
                    {filteredEntries.map((entry) => (
                      <IPCell key={entry.ip} entry={entry} statusColor={statusColor} statusLabel={statusLabel} onFreeIPClick={handleFreeIPClick} />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </>
        )}

        {/* Loading state */}
        {ipamLoading && (
          <div className="flex items-center justify-center py-16">
            <RefreshCw className="h-8 w-8 animate-spin text-muted-foreground" />
          </div>
        )}

        {/* Empty state */}
        {!selectedSubnetId && !ipamLoading && (
          <Card>
            <CardContent className="py-16 text-center text-muted-foreground">
              <Grid3X3 className="h-16 w-16 mx-auto mb-4 opacity-30" />
              <p className="text-lg">{t("ipam.selectSubnetMessage")}</p>
            </CardContent>
          </Card>
        )}

        {/* Create device modal */}
        {createForIP && selectedSubnet && (
          <QuickCreateDeviceModal
            ip={createForIP}
            subnet={selectedSubnet}
            onSuccess={handleDeviceCreated}
            onCancel={() => setCreateForIP(null)}
          />
        )}
      </div>
    </div>
  );
}

function IPCell({
  entry,
  statusColor,
  statusLabel,
  onFreeIPClick,
}: {
  entry: IPAMEntry;
  statusColor: (e: IPAMEntry) => string;
  statusLabel: (s: IPAMEntry["status"]) => string;
  onFreeIPClick: (ip: string) => void;
}) {
  const { t } = useTranslation();
  const lastOctet = entry.ip.split(".").pop();
  const tooltipParts = [entry.ip, statusLabel(entry.status)];
  if (entry.online === true) tooltipParts.push(`${t("ipam.online")}`);
  else if (entry.online === false) tooltipParts.push(`${t("ipam.offline")}`);
  if (entry.latency_ms != null) tooltipParts.push(`${t("ipam.latency")}: ${entry.latency_ms}ms`);
  if (entry.device_name) tooltipParts.push(`${t("ipam.device")}: ${entry.device_name}`);
  if (entry.interface_name) tooltipParts.push(`${t("ipam.interface")}: ${entry.interface_name}`);
  if (entry.mac_address) tooltipParts.push(`MAC: ${entry.mac_address}`);
  if (entry.status === "free") tooltipParts.push(`+ ${t("ipam.addDevice")}`);

  const isFree = entry.status === "free";

  const cell = (
    <div
      className={`w-10 h-10 rounded flex items-center justify-center text-xs font-mono
        ${statusColor(entry)} text-white hover:opacity-80 transition-opacity
        ${isFree || entry.device_id ? "cursor-pointer" : "cursor-default"}`}
      title={tooltipParts.join("\n")}
      onClick={isFree ? () => onFreeIPClick(entry.ip) : undefined}
    >
      {lastOctet}
    </div>
  );

  if (entry.device_id) {
    return (
      <Link href={`/devices?highlight=${entry.device_id}`}>
        {cell}
      </Link>
    );
  }
  return cell;
}

function IPTable({ entries, hasPingData, onFreeIPClick }: { entries: IPAMEntry[]; hasPingData: boolean; onFreeIPClick: (ip: string) => void }) {
  const { t } = useTranslation();
  const [page, setPage] = useState(0);
  const pageSize = 100;
  const paged = entries.slice(page * pageSize, (page + 1) * pageSize);
  const totalPages = Math.ceil(entries.length / pageSize);

  return (
    <div>
      <div className="border rounded-md overflow-auto max-h-[500px]">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-background border-b">
            <tr>
              <th className="text-left px-3 py-2">{t("ipam.ip")}</th>
              <th className="text-left px-3 py-2">{t("common.status")}</th>
              {hasPingData && <th className="text-left px-3 py-2">Ping</th>}
              <th className="text-left px-3 py-2">{t("ipam.device")}</th>
              <th className="text-left px-3 py-2">{t("ipam.interface")}</th>
              <th className="text-left px-3 py-2">MAC</th>
              <th className="text-left px-3 py-2">{t("common.actions")}</th>
            </tr>
          </thead>
          <tbody>
            {paged.map((entry) => (
              <tr key={entry.ip} className="border-b hover:bg-muted/50">
                <td className="px-3 py-1.5 font-mono">{entry.ip}</td>
                <td className="px-3 py-1.5">
                  <Badge variant={entry.status === "used" ? "destructive" : entry.status === "free" ? "default" : "secondary"}>
                    {entry.status}
                  </Badge>
                </td>
                {hasPingData && (
                  <td className="px-3 py-1.5">
                    {entry.online === true ? (
                      <span className="flex items-center gap-1 text-green-600">
                        <Circle className="h-3 w-3 fill-green-500" />
                        {entry.latency_ms != null ? `${entry.latency_ms}ms` : t("ipam.online")}
                      </span>
                    ) : entry.online === false ? (
                      <span className="flex items-center gap-1 text-gray-400">
                        <Circle className="h-3 w-3 fill-gray-400" />
                        {t("ipam.offline")}
                      </span>
                    ) : (
                      <span className="text-muted-foreground">-</span>
                    )}
                  </td>
                )}
                <td className="px-3 py-1.5">{entry.device_name || "-"}</td>
                <td className="px-3 py-1.5">{entry.interface_name || "-"}</td>
                <td className="px-3 py-1.5 font-mono text-xs">{entry.mac_address || "-"}</td>
                <td className="px-3 py-1.5">
                  {entry.device_id ? (
                    <Link href={`/devices?highlight=${entry.device_id}`}>
                      <ExternalLink className="h-4 w-4 text-muted-foreground hover:text-foreground" />
                    </Link>
                  ) : entry.status === "free" ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-6 px-2 text-xs text-green-700 hover:text-green-800 hover:bg-green-50"
                      onClick={() => onFreeIPClick(entry.ip)}
                    >
                      <Plus className="h-3 w-3 mr-1" />
                      {t("ipam.addDevice")}
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 mt-4">
          <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>
            {t("common.previous")}
          </Button>
          <span className="text-sm text-muted-foreground">
            {t("common.page", { current: String(page + 1), total: String(totalPages) })}
          </span>
          <Button variant="outline" size="sm" disabled={page >= totalPages - 1} onClick={() => setPage(page + 1)}>
            {t("common.next")}
          </Button>
        </div>
      )}
    </div>
  );
}

function QuickCreateDeviceModal({
  ip,
  subnet,
  onSuccess,
  onCancel,
}: {
  ip: string;
  subnet: Subnet;
  onSuccess: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [formData, setFormData] = useState({
    name: "",
    hostname: "",
    location_id: null as number | null,
    sector_id: null as number | null,
    instalacion_id: null as number | null,
    detail: "",
    model: "",
    brand: "",
    asset_type: null as number | null,
    network_level: null as number | null,
    interface_name: "eth0",
  });
  const [error, setError] = useState<string | null>(null);

  const { data: assetTypes } = useQuery({
    queryKey: ["asset-types"],
    queryFn: () => assetTypeService.getAssetTypes(),
  });

  const { data: networkLevels } = useQuery({
    queryKey: ["network-levels"],
    queryFn: () => networkLevelService.getNetworkLevels(),
  });

  const { data: locations } = useQuery({
    queryKey: ["locations"],
    queryFn: () => locationService.getLocations(),
  });

  const { data: sectors } = useQuery({
    queryKey: ["sectors"],
    queryFn: () => sectorService.getSectors(),
  });

  const { data: instalaciones } = useQuery({
    queryKey: ["instalaciones"],
    queryFn: () => instalacionService.getInstalaciones(),
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      // 1. Create device
      const deviceData: Record<string, unknown> = { name: formData.name };
      if (formData.hostname) deviceData.hostname = formData.hostname;
      if (formData.location_id) deviceData.location_id = formData.location_id;
      if (formData.sector_id) deviceData.sector_id = formData.sector_id;
      if (formData.instalacion_id) deviceData.instalacion_id = formData.instalacion_id;
      if (formData.detail) deviceData.detail = formData.detail;
      if (formData.model) deviceData.model = formData.model;
      if (formData.brand) deviceData.brand = formData.brand;
      if (formData.asset_type) deviceData.asset_type = formData.asset_type;
      if (formData.network_level) deviceData.network_level = formData.network_level;

      const device = await deviceService.createDevice(deviceData as any);

      // 2. Create interface with the IP and subnet
      await deviceService.createInterface(device.id, {
        name: formData.interface_name || "eth0",
        ip_address: ip,
        subnet_id: subnet.id,
        netmask: subnet.netmask,
        default_gateway: subnet.default_gateway,
        is_primary: true,
      });

      return device;
    },
    onSuccess: () => {
      onSuccess();
    },
    onError: (err: any) => {
      setError(err?.response?.data?.detail || err.message || "Error al crear dispositivo");
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!formData.name.trim()) {
      setError(t("subnets.nameRequired"));
      return;
    }
    createMutation.mutate();
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
      <div className="bg-background p-6 rounded-lg shadow-lg max-w-2xl w-full max-h-[90vh] overflow-y-auto">
        <h2 className="text-xl font-bold mb-1">{t("ipam.addDevice")}</h2>
        <p className="text-sm text-muted-foreground mb-4">
          IP: <span className="font-mono font-semibold">{ip}</span> &mdash; {t("devices.subnet")}: <span className="font-semibold">{subnet.name}</span> ({subnet.subnet})
        </p>

        {error && (
          <div className="bg-destructive/10 text-destructive text-sm px-3 py-2 rounded mb-4">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="text-sm font-medium">{t("common.name")} *</label>
              <Input
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                placeholder={t("common.name")}
                required
                autoFocus
              />
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.hostname")}</label>
              <Input
                value={formData.hostname}
                onChange={(e) => setFormData({ ...formData, hostname: e.target.value })}
                placeholder="server01"
              />
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.interfaceName")}</label>
              <Input
                value={formData.interface_name}
                onChange={(e) => setFormData({ ...formData, interface_name: e.target.value })}
                placeholder="eth0"
              />
            </div>
            <div>
              <label className="text-sm font-medium">IP</label>
              <Input value={ip} disabled className="font-mono bg-muted" />
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.location")}</label>
              <Select
                value={formData.location_id?.toString() || ""}
                onValueChange={(value) => {
                  setFormData({
                    ...formData,
                    location_id: value ? parseInt(value) : null,
                    sector_id: null,
                    instalacion_id: null,
                  });
                }}
              >
                <SelectTrigger>
                  <SelectValue placeholder={t("devices.selectLocation")} />
                </SelectTrigger>
                <SelectContent>
                  {locations?.map((loc) => (
                    <SelectItem key={loc.id} value={loc.id.toString()}>{loc.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.sector")}</label>
              <Select
                value={formData.sector_id?.toString() || ""}
                onValueChange={(value) => {
                  setFormData({ ...formData, sector_id: value ? parseInt(value) : null, instalacion_id: null });
                }}
                disabled={!formData.location_id}
              >
                <SelectTrigger>
                  <SelectValue placeholder={formData.location_id ? t("devices.selectSector") : t("devices.selectLocationFirst")} />
                </SelectTrigger>
                <SelectContent>
                  {sectors?.filter((s) => s.location_id === formData.location_id).map((s) => (
                    <SelectItem key={s.id} value={s.id.toString()}>{s.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.installation")}</label>
              <Select
                value={formData.instalacion_id?.toString() || ""}
                onValueChange={(value) => setFormData({ ...formData, instalacion_id: value ? parseInt(value) : null })}
                disabled={!formData.sector_id}
              >
                <SelectTrigger>
                  <SelectValue placeholder={formData.sector_id ? t("devices.selectInstallation") : t("devices.selectSectorFirst")} />
                </SelectTrigger>
                <SelectContent>
                  {instalaciones?.filter((i) => i.locacion_id === formData.sector_id).map((i) => (
                    <SelectItem key={i.id} value={i.id.toString()}>{i.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.assetType")}</label>
              <Select value={formData.asset_type?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, asset_type: value ? parseInt(value) : null })}>
                <SelectTrigger>
                  <SelectValue placeholder={t("devices.selectType")} />
                </SelectTrigger>
                <SelectContent>
                  {assetTypes?.map((type) => (
                    <SelectItem key={type.id} value={type.id.toString()}>{type.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.networkLevel")}</label>
              <Select value={formData.network_level?.toString() || ""} onValueChange={(value) => setFormData({ ...formData, network_level: value ? parseInt(value) : null })}>
                <SelectTrigger>
                  <SelectValue placeholder={t("devices.selectLevel")} />
                </SelectTrigger>
                <SelectContent>
                  {networkLevels?.map((nl) => (
                    <SelectItem key={nl.id} value={nl.id.toString()}>{nl.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.model")}</label>
              <Input
                value={formData.model}
                onChange={(e) => setFormData({ ...formData, model: e.target.value })}
              />
            </div>
            <div>
              <label className="text-sm font-medium">{t("devices.brand")}</label>
              <Input
                value={formData.brand}
                onChange={(e) => setFormData({ ...formData, brand: e.target.value })}
              />
            </div>
            <div className="col-span-2">
              <label className="text-sm font-medium">{t("devices.detail")}</label>
              <textarea
                className="flex min-h-[60px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                value={formData.detail}
                onChange={(e) => setFormData({ ...formData, detail: e.target.value })}
                placeholder={t("devices.detailPlaceholder")}
              />
            </div>
          </div>

          <div className="flex gap-2 justify-end">
            <Button type="button" variant="outline" onClick={onCancel}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? t("devices.creating") : t("devices.createDevice")}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
