import { Suspense } from "react";

import { VoucherEntry } from "@/components/VoucherEntry";

export default function NewVoucherPage() {
  return (
    <Suspense fallback={<div className="loading-screen">Preparing voucher entry…</div>}>
      <VoucherEntry />
    </Suspense>
  );
}
