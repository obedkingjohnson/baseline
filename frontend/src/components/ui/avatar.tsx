import * as React from "react"
import * as AvatarPrimitive from "@radix-ui/react-avatar"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

/** Slightly rounded squares. Small marks match the 6px input radius; the large profile mark is 8px. */
export const avatarRadiusClass = {
  sm: "rounded-[6px]",
  md: "rounded-[6px]",
  lg: "rounded-[8px]",
} as const

const avatarVariants = cva(
  "relative inline-flex shrink-0 items-center justify-center overflow-hidden font-semibold",
  {
    variants: {
      size: {
        sm: `size-8 text-xs ${avatarRadiusClass.sm}`,
        md: `size-14 text-lg ${avatarRadiusClass.md}`,
        lg: `size-20 text-2xl ${avatarRadiusClass.lg}`,
      },
    },
    defaultVariants: { size: "sm" },
  },
)

function Avatar({
  className,
  size,
  ...props
}: React.ComponentProps<typeof AvatarPrimitive.Root> & VariantProps<typeof avatarVariants>) {
  return (
    <AvatarPrimitive.Root
      data-slot="avatar"
      className={cn(avatarVariants({ size }), className)}
      {...props}
    />
  )
}

function AvatarImage({
  className,
  ...props
}: React.ComponentProps<typeof AvatarPrimitive.Image>) {
  return (
    <AvatarPrimitive.Image
      data-slot="avatar-image"
      className={cn("aspect-square size-full", className)}
      {...props}
    />
  )
}

function AvatarFallback({
  className,
  ...props
}: React.ComponentProps<typeof AvatarPrimitive.Fallback>) {
  return (
    <AvatarPrimitive.Fallback
      data-slot="avatar-fallback"
      className={cn(
        "bg-muted flex size-full items-center justify-center",
        className
      )}
      {...props}
    />
  )
}

export { Avatar, AvatarImage, AvatarFallback }
