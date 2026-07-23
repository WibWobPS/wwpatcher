import { useCallback, useEffect, useRef, useState } from "react";
import { Upload, Server, Loader2, CheckCircle2, XCircle, Download,
  Smartphone, Apple } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { cn } from "@/lib/utils";

type Info = {
  platform: "ios" | "android";
  appName: string | null;
  bundleId?: string | null;
  package?: string | null;
  version: string | null;
  build: string | null;
  launchingUrl: string | null;
  launchingZone?: string | null;
  canResign: boolean;
  job: string;
  tools?: Record<string, boolean>;
};

type Result = {
  platform: string;
  changes: Record<string, string>;
  resigned: boolean;
  download: string;
  log: string[];
  error?: string;
};

const empty = { launchingUrl: "", appName: "", version: "", build: "", bundleId: "", package: "" };

export default function App() {
  const [info, setInfo] = useState<Info | null>(null);
  const [fields, setFields] = useState({ ...empty });
  const [resign, setResign] = useState(true);
  const [busy, setBusy] = useState<"idle" | "inspect" | "patch">("idle");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const upload = useCallback(async (file: File) => {
    setBusy("inspect"); setError(null); setResult(null); setInfo(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/inspect", { method: "POST", body: fd });
      if (!res.ok) throw new Error(await res.text());
      const data: Info = await res.json();
      setInfo(data);
      setFields({
        ...empty,
        launchingUrl: data.launchingUrl ?? "",
        appName: data.appName ?? "",
        version: data.version ?? "",
        build: data.build ?? "",
        bundleId: data.bundleId ?? "",
        package: data.package ?? "",
      });
    } catch (e: any) {
      setError(e.message || "Could not read that file.");
    } finally {
      setBusy("idle");
    }
  }, []);

  const patch = useCallback(async () => {
    if (!info) return;
    setBusy("patch"); setError(null); setResult(null);
    try {
      const res = await fetch("/api/patch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job: info.job, resign, ...fields }),
      });
      const data: Result = await res.json();
      if (!res.ok || data.error) { setError(data.error || "Patch failed."); setResult(data); }
      else setResult(data);
    } catch (e: any) {
      setError(e.message || "Patch request failed.");
    } finally {
      setBusy("idle");
    }
  }, [info, fields, resign]);

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault(); setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) upload(file);
  };

  const set = (k: keyof typeof fields) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setFields((f) => ({ ...f, [k]: e.target.value }));

  const isIos = info?.platform === "ios";

  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <header className="mb-8 flex items-center gap-3">
          <Server className="h-6 w-6" />
          <div>
            <h1 className="text-lg font-semibold tracking-tight">WWR Patcher</h1>
            <p className="text-sm text-muted-foreground">
              Point a Wibble Wobble build at your private server, edit its metadata, and resign it.
            </p>
          </div>
        </header>

        {!info && (
          <Card>
            <CardContent className="p-0">
              <button
                onClick={() => fileRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                className={cn(
                  "flex w-full flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed px-6 py-16 text-center transition-colors",
                  dragging ? "border-ring bg-accent" : "border-border hover:bg-accent/50"
                )}
              >
                {busy === "inspect" ? (
                  <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                ) : (
                  <Upload className="h-8 w-8 text-muted-foreground" />
                )}
                <div>
                  <p className="text-sm font-medium">Drop an .apk or .ipa here</p>
                  <p className="text-xs text-muted-foreground">or click to choose a file</p>
                </div>
              </button>
              <input
                ref={fileRef}
                type="file"
                accept=".apk,.ipa"
                className="hidden"
                onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
              />
            </CardContent>
          </Card>
        )}

        {info && (
          <div className="space-y-6">
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div className="flex items-center gap-3">
                  {isIos ? <Apple className="h-5 w-5" /> : <Smartphone className="h-5 w-5" />}
                  <div>
                    <CardTitle className="text-base">{info.appName || "Unknown app"}</CardTitle>
                    <CardDescription>
                      {isIos ? info.bundleId : info.package} · {info.platform.toUpperCase()}
                    </CardDescription>
                  </div>
                </div>
                <Button variant="ghost" size="sm" onClick={() => { setInfo(null); setResult(null); setError(null); }}>
                  Change file
                </Button>
              </CardHeader>
              <CardContent className="space-y-4">
                <Field label="Launching URL (your private server)">
                  <Input value={fields.launchingUrl} onChange={set("launchingUrl")}
                    placeholder="https://your-server.example.com" />
                  <p className="mt-1 text-xs text-muted-foreground">
                    The /hsp path is appended automatically.
                    {info.launchingZone ? ` Active zone: ${info.launchingZone}.` : ""}
                  </p>
                </Field>

                <div className="grid grid-cols-2 gap-4">
                  <Field label="App name">
                    <Input value={fields.appName} onChange={set("appName")} />
                  </Field>
                  <Field label={isIos ? "Bundle id" : "Package"}>
                    <Input value={isIos ? fields.bundleId : fields.package}
                      onChange={set(isIos ? "bundleId" : "package")}
                      disabled={!isIos} />
                  </Field>
                  <Field label="Version">
                    <Input value={fields.version} onChange={set("version")} />
                  </Field>
                  <Field label={isIos ? "Build" : "Version code"}>
                    <Input value={fields.build} onChange={set("build")} />
                  </Field>
                </div>

                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={resign} onChange={(e) => setResign(e.target.checked)}
                    className="h-4 w-4 rounded border-border" />
                  Resign after patching
                </label>

                {!info.canResign && resign && (
                  <p className="rounded-md border border-border bg-muted px-3 py-2 text-xs text-muted-foreground">
                    {isIos
                      ? "No codesigning identity found. Install one in Xcode, or turn off resigning and sign with a sideload tool."
                      : "Android signing tools (apktool, apksigner, zipalign) are not all installed on the server."}
                  </p>
                )}

                <Button className="w-full" onClick={patch} disabled={busy !== "idle"}>
                  {busy === "patch" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                  {busy === "patch" ? "Patching" : "Patch and resign"}
                </Button>
              </CardContent>
            </Card>

            {error && (
              <Card className="border-destructive/50">
                <CardContent className="flex items-start gap-3 pt-6">
                  <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-destructive" />
                  <div className="text-sm">
                    <p className="font-medium">Patch failed</p>
                    <p className="text-muted-foreground">{error}</p>
                  </div>
                </CardContent>
              </Card>
            )}

            {result && !result.error && (
              <Card className="border-primary/20">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <CheckCircle2 className="h-5 w-5" /> Done
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
                    {Object.entries(result.changes).map(([k, v]) => (
                      <div key={k}>
                        <dt className="text-xs uppercase tracking-wide text-muted-foreground">{k}</dt>
                        <dd className="truncate font-medium">{v}</dd>
                      </div>
                    ))}
                    <div>
                      <dt className="text-xs uppercase tracking-wide text-muted-foreground">Resigned</dt>
                      <dd className="font-medium">{result.resigned ? "yes" : "no"}</dd>
                    </div>
                  </dl>
                  <a href={result.download}>
                    <Button className="w-full" variant="default">
                      <Download className="h-4 w-4" /> Download patched {isIos ? "IPA" : "APK"}
                    </Button>
                  </a>
                  {isIos && (
                    <p className="text-xs text-muted-foreground">
                      A development-signed IPA installs through a sideload tool
                      (AltStore, Sideloadly) or on a device registered to the signing
                      account. It will not install straight from Safari on stock iOS.
                    </p>
                  )}
                </CardContent>
              </Card>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      {children}
    </div>
  );
}
