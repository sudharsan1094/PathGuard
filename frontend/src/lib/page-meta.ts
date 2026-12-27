import { pathguard } from "@/lib/pathguard/client";

/** Title and share tags for one page. */
export function pageMeta(page: string, description: string) {
  const title = `${page} | PathGuard${pathguard.capabilities.dataSource === "demo_fixture" ? " demo" : ""}`;
  return {
    meta: [
      { title },
      { name: "description", content: description },
      { property: "og:title", content: title },
      { property: "og:description", content: description },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  };
}
