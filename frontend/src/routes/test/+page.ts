import { error } from "@sveltejs/kit";
import { dev } from "$app/environment";

// The /test setup-wizard route is a development helper. It is not part of the
// public product surface, so it must not be reachable in production builds
// (previously it shipped as a routable page in the static bundle).
export const prerender = false;

/** @type {import('./$types').PageLoad} */
export function load() {
  if (!dev) {
    throw error(404, "Not found");
  }
}
