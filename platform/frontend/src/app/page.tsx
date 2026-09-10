import { redirect } from "next/navigation";

/**
 * The root is not a landing page. Anyone who reaches it wants either the
 * dashboard or the board, and the dashboard's own guard sends them to /login if
 * they are not signed in.
 */
export default function Home() {
  redirect("/admin");
}
