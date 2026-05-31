import { type HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

const avatarVariants = cva(
  "inline-grid place-items-center rounded-full font-semibold select-none",
  {
    variants: {
      size: {
        sm: "h-6  w-6  text-[10px]",
        md: "h-7  w-7  text-[12px]",
        lg: "h-10 w-10 text-[14px]",
      },
      tone: {
        neutral: "bg-surface-2 text-text-2",
        brand:   "bg-brand-100  text-brand-700",
        info:    "bg-info-50    text-info-500",
        success: "bg-success-50 text-success-500",
        warning: "bg-warning-50 text-warning-500",
      },
    },
    defaultVariants: { size: "md", tone: "brand" },
  },
);

export interface AvatarProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof avatarVariants> {
  initials: string;
}

export function Avatar({
  initials,
  size,
  tone,
  className,
  ...props
}: AvatarProps) {
  return (
    <span
      className={cn(avatarVariants({ size, tone }), className)}
      aria-hidden
      {...props}
    >
      {initials}
    </span>
  );
}
