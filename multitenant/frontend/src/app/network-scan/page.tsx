"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "@/lib/errors";
import { subnetService, networkScanService, assetTypeService } from "@/lib/services";
import { Subnet, NetworkScanResponse, NetworkScanResult, AssetType } from "@/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Combobox } from "@/components/ui/combobox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Radar, Plus, Loader2 } from "lucide-react";
import { useTranslation } from "@/i18n/i18n-provider";
import { AdminGuard } from "@/components/admin-guard";

export default function NetworkScanPage() {
  return (
    <AdminGuard>
      <NetworkScanPageContent />
    </AdminGuard>
  );
}

function NetworkScanPageContent() {
  const queryClient = useQueryClient();
  const [selectedSubnetId, setSelectedSubnetId] = useState<number | null>(null);
  const [scanResult, setScanResult] = useState<NetworkScanResponse | null>(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [selectedIP, setSelectedIP] = useState<string>("");
  const [addForm, setAddForm] = useState({ name: "", hostname: "", asset_type: null as number | null });
  const [filterOnline, setFilterOnline] = useState<string>("all");
  const { t } = useTranslation();

  const { data: subnets } = useQuery({
    queryKey: ["subnets"],
    queryFn: () => subnetService.getSubnets(),
  });

  const { data: assetTypes } = useQuery({
    queryKey: ["asset-types"],
    queryFn: () => assetTypeService.getAssetTypes(),
  });

  const scanMutation = useMutation({
    mutationFn: (subnetId: number) => networkScanService.scanSubnet(subnetId),
    onSuccess: (data) => {
      setScanResult(data);
    },
    onError: (error) => alert(errorDetail(error, t("common.error"))),
  });

  const quickAddMutation = useMutation({
    mutationFn: () => {
      if (!selectedSubnetId) throw new Error("No subnet selected");
      return networkScanService.quickAddDevice({
        ip_address: selectedIP,
        name: addForm.name,
        subnet_id: selectedSubnetId,
        hostname: addForm.hostname || undefined,
        asset_type: addForm.asset_type || undefined,
      });
    },
    onSuccess: () => {
      setShowAddModal(false);
      setAddForm({ name: "", hostname: "", asset_type: null });
      setSelectedIP("");
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      // Re-scan to update results
      if (selectedSubnetId) {
        scanMutation.mutate(selectedSubnetId);
      }
    },
  });

  const handleScan = () => {
    if (selectedSubnetId) {
      setScanResult(null);
      scanMutation.mutate(selectedSubnetId);
    }
  };

  const handleQuickAdd = (ip: string) => {
    setSelectedIP(ip);
    setAddForm({ name: "", hostname: "", asset_type: null });
    setShowAddModal(true);
  };

  const filteredResults = scanResult?.results.filter((r) => {
    if (filterOnline === "online") return r.online;
    if (filterOnline === "offline") return !r.online;
    if (filterOnline === "new") return r.online && !r.is_registered;
    return true;
  });

  return (
    <div className="min-h-screen bg-background">
      <div className="container mx-auto p-6">
        <h1 className="text-3xl font-bold mb-6">{t("networkScan.title")}</h1>

        <Card className="mb-6">
          <CardContent className="pt-6">
            <div className="flex gap-4 items-end">
              <div className="flex-1">
                <label className="text-sm font-medium mb-1 block">{t("networkScan.selectSubnet")}</label>
                <Combobox
                  value={selectedSubnetId?.toString() || ""}
                  onValueChange={(value) => {
                    setSelectedSubnetId(parseInt(value));
                    setScanResult(null);
                  }}
                  options={(subnets || []).map((subnet) => ({ value: subnet.id.toString(), label: `${subnet.name} (${subnet.subnet})` }))}
                  placeholder={t("networkScan.selectSubnetPlaceholder")}
                  searchPlaceholder="Buscar subred..."
                />
              </div>
              <Button
                onClick={handleScan}
                disabled={!selectedSubnetId || scanMutation.isPending}
              >
                {scanMutation.isPending ? (
                  <>
                    <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                    {t("networkScan.scanning")}
                  </>
                ) : (
                  <>
                    <Radar className="h-4 w-4 mr-2" />
                    {t("networkScan.scan")}
                  </>
                )}
              </Button>
            </div>
          </CardContent>
        </Card>

        {scanMutation.isPending && (
          <Card className="mb-6">
            <CardContent className="pt-6">
              <div className="text-center">
                <Loader2 className="h-8 w-8 animate-spin mx-auto mb-4" />
                <p className="text-muted-foreground">{t("networkScan.scanningMessage")}</p>
              </div>
            </CardContent>
          </Card>
        )}

        {scanResult && (
          <>
            <p className="text-sm text-muted-foreground mb-4">
              {t("networkScan.scannedBy")}:{" "}
              <span className="font-medium text-foreground">
                {scanResult.collector_name !== null
                  ? `${t("networkScan.collector")} ${scanResult.collector_name}`
                  : t("networkScan.server")}
              </span>
            </p>
            <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-6">
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm text-muted-foreground">{t("networkScan.scannedIps")}</p>
                  <p className="text-2xl font-bold">{scanResult.scanned_ips}</p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm text-muted-foreground">{t("networkScan.onlineCount")}</p>
                  <p className="text-2xl font-bold text-green-600">{scanResult.online_count}</p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm text-muted-foreground">{t("networkScan.offlineCount")}</p>
                  <p className="text-2xl font-bold text-gray-500">{scanResult.offline_count}</p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm text-muted-foreground">{t("networkScan.registeredCount")}</p>
                  <p className="text-2xl font-bold text-blue-600">{scanResult.registered_count}</p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm text-muted-foreground">{t("networkScan.newCount")}</p>
                  <p className="text-2xl font-bold text-orange-600">{scanResult.new_count}</p>
                </CardContent>
              </Card>
            </div>

            <div className="flex gap-2 mb-4">
              <Button
                variant={filterOnline === "all" ? "default" : "outline"}
                size="sm"
                onClick={() => setFilterOnline("all")}
              >
                {t("common.all")} ({scanResult.results.length})
              </Button>
              <Button
                variant={filterOnline === "online" ? "default" : "outline"}
                size="sm"
                onClick={() => setFilterOnline("online")}
              >
                {t("networkScan.onlineCount")} ({scanResult.online_count})
              </Button>
              <Button
                variant={filterOnline === "offline" ? "default" : "outline"}
                size="sm"
                onClick={() => setFilterOnline("offline")}
              >
                {t("networkScan.offlineCount")} ({scanResult.offline_count})
              </Button>
              <Button
                variant={filterOnline === "new" ? "default" : "outline"}
                size="sm"
                onClick={() => setFilterOnline("new")}
              >
                {t("networkScan.newCount")} ({scanResult.new_count})
              </Button>
            </div>

            <div className="border rounded-md">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="py-2">{t("networkScan.ip")}</TableHead>
                    <TableHead className="py-2">{t("common.status")}</TableHead>
                    <TableHead className="py-2">{t("networkScan.latency")}</TableHead>
                    <TableHead className="py-2">{t("networkScan.registered")}</TableHead>
                    <TableHead className="py-2">{t("networkScan.device")}</TableHead>
                    <TableHead className="text-right py-2">{t("common.actions")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredResults?.map((result) => (
                    <TableRow key={result.ip}>
                      <TableCell className="py-2 font-mono">{result.ip}</TableCell>
                      <TableCell className="py-2">
                        {result.online ? (
                          <Badge className="bg-green-500/15 text-green-700 border-green-300" variant="outline">
                            Online
                          </Badge>
                        ) : (
                          <Badge variant="secondary">Offline</Badge>
                        )}
                      </TableCell>
                      <TableCell className="py-2">
                        {result.latency_ms !== null ? `${result.latency_ms}ms` : "-"}
                      </TableCell>
                      <TableCell className="py-2">
                        {result.is_registered ? (
                          <Badge className="bg-blue-500/15 text-blue-700 border-blue-300" variant="outline">
                            {t("networkScan.registered")}
                          </Badge>
                        ) : (
                          <span className="text-muted-foreground">-</span>
                        )}
                      </TableCell>
                      <TableCell className="py-2">{result.device_name || "-"}</TableCell>
                      <TableCell className="text-right py-2">
                        {result.online && !result.is_registered && (
                          <Button size="sm" variant="outline" onClick={() => handleQuickAdd(result.ip)}>
                            <Plus className="h-3 w-3 mr-1" /> {t("networkScan.add")}
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            {filteredResults?.length === 0 && (
              <div className="text-center py-8">
                <p className="text-muted-foreground">{t("networkScan.noResults")}</p>
              </div>
            )}
          </>
        )}

        {showAddModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-background p-6 rounded-lg shadow-lg max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">{t("networkScan.addDevice")}</h2>
              <p className="text-sm text-muted-foreground mb-4">IP: <span className="font-mono font-bold">{selectedIP}</span></p>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  quickAddMutation.mutate();
                }}
                className="space-y-4"
              >
                <div>
                  <label className="text-sm font-medium">{t("common.name")} *</label>
                  <Input
                    value={addForm.name}
                    onChange={(e) => setAddForm({ ...addForm, name: e.target.value })}
                    placeholder={t("networkScan.deviceName")}
                    required
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">Hostname</label>
                  <Input
                    value={addForm.hostname}
                    onChange={(e) => setAddForm({ ...addForm, hostname: e.target.value })}
                    placeholder="hostname"
                  />
                </div>
                <div>
                  <label className="text-sm font-medium">{t("devices.assetType")}</label>
                  <Combobox
                    value={addForm.asset_type?.toString() || ""}
                    onValueChange={(value) => setAddForm({ ...addForm, asset_type: value ? parseInt(value) : null })}
                    options={(assetTypes || []).map((type) => ({ value: type.id.toString(), label: type.name }))}
                    placeholder={t("devices.selectType")}
                    searchPlaceholder="Buscar tipo..."
                  />
                </div>
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setShowAddModal(false)}>
                    {t("common.cancel")}
                  </Button>
                  <Button type="submit" disabled={quickAddMutation.isPending}>
                    {quickAddMutation.isPending ? t("common.saving") : t("networkScan.add")}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
