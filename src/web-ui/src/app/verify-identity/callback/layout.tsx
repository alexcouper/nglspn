import { Suspense, type ReactNode } from "react";

export default function VerifyIdentityCallbackLayout({ children }: { children: ReactNode }) {
  return <Suspense>{children}</Suspense>;
}
