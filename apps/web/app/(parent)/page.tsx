import { redirect } from "next/navigation";

// Legacy /parent route group — superseded by app/parent/. Redirect
// any stray request to the new canonical URL.
export default function Legacy() {
  redirect("/parent");
}
