// Legacy route-group layout — preserved only so the (parent)/*
// redirect stubs continue to compile. All real parent UI lives at
// app/parent/.
export default function LegacyParentLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return <>{children}</>;
}
