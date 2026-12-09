import { Suspense } from "react";
import { Loading } from "@/components/ui";
import AppRoutes from "./routes";

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <AppRoutes />
    </Suspense>
  );
}
