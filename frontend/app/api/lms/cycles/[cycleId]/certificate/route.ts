import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { BACKEND_TOKEN_COOKIE_NAME } from "@/lib/auth-token";
import { extractFastAPIError } from "@/lib/fastapi-error";
import { FASTAPI_V1 } from "@/lib/server/fastapi-client";

/** GET /api/lms/cycles/[cycleId]/certificate — get certificate download URL */
export async function GET(
  _req: Request,
  { params }: { params: { cycleId: string } }
) {
  const token = cookies().get(BACKEND_TOKEN_COOKIE_NAME)?.value;
  if (!token) return NextResponse.json({ error: "Please sign in again." }, { status: 401 });

  try {
    const upstream = await fetch(`${FASTAPI_V1}/lms/cycles/${params.cycleId}/certificate`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
      redirect: "manual", // don't follow redirect — return the URL to the client
    });

    // 3xx = storage redirect — extract and return the Location header
    if (upstream.status >= 300 && upstream.status < 400) {
      const location = upstream.headers.get("location");
      if (location) return NextResponse.json({ download_url: location });
    }

    if (!upstream.ok) {
      const data = await upstream.json().catch(() => null);
      return NextResponse.json({ error: extractFastAPIError(data) }, { status: upstream.status });
    }

    const data = await upstream.json().catch(() => null);
    return NextResponse.json(data);
  } catch {
    return NextResponse.json({ error: "Couldn't reach the backend." }, { status: 503 });
  }
}
