import * as React from "react"

import { cn } from "@/lib/utils"

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "file:text-foreground placeholder:text-[#6B6560] selection:bg-accent selection:text-white border-[#E7E3DC] h-8 w-full min-w-0 rounded-lg border bg-white px-3 text-[13px] shadow-none outline-none file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-[13px] file:font-medium disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:border-[#6B6560]",
        className
      )}
      {...props}
    />
  )
}

export { Input }
