export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const releases: Record<string, { env: string; filename: string }> = {
  entregador: { env: "DRIVER_APK_URL", filename: "Fomizero-Entregador.apk" },
  gestao: { env: "GESTAO_APK_URL", filename: "Fomizero-Gestao.apk" },
};

async function serveApk(request: Request, app: string, head: boolean) {
  const release = Object.prototype.hasOwnProperty.call(releases, app) ? releases[app] : null;
  if (!release) return new Response("Aplicativo não encontrado.", { status: 404 });

  let url: URL;
  try {
    url = new URL(process.env[release.env] || "");
    if (url.protocol !== "https:" || url.hostname !== "github.com" ||
      !url.pathname.startsWith("/gabrielribeirogpx-arch/Super-Saas-Delivery/releases/download/") ||
      !url.pathname.toLowerCase().endsWith(".apk")) throw new Error("Invalid release URL");
  } catch {
    return new Response("Download indisponível no momento.", { status: 503 });
  }

  const headers = new Headers();
  const range = request.headers.get("range");
  if (range) headers.set("range", range);
  try {
    const upstream = await fetch(url, { method: head ? "HEAD" : "GET", headers, redirect: "follow", cache: "no-store", signal: request.signal });
    if (!upstream.ok) return new Response("Não foi possível baixar o aplicativo.", { status: upstream.status === 416 ? 416 : 502 });
    const responseHeaders = new Headers({
      "Content-Type": "application/vnd.android.package-archive",
      "Content-Disposition": `attachment; filename="${release.filename}"`,
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    });
    for (const name of ["content-length", "content-range", "accept-ranges"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    return new Response(head ? null : upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return new Response("Não foi possível baixar o aplicativo.", { status: 502 });
  }
}

type Context = { params: Promise<{ app: string }> };
export async function GET(request: Request, { params }: Context) {
  return serveApk(request, (await params).app, false);
}
export async function HEAD(request: Request, { params }: Context) {
  return serveApk(request, (await params).app, true);
}
