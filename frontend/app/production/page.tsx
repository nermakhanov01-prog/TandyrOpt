import { ProductionManager } from "@/features/production/ProductionManager";

export default function BakerProductionWorkspacePage() {
  return (
    <main className="mx-auto min-h-screen max-w-5xl bg-cream-100 px-4 py-6">
      <ProductionManager bakerMode />
    </main>
  );
}
