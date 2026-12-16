"use client";

import {
  NestedLexicalEditor,
  type DirectiveDescriptor,
  type DirectiveEditorProps,
} from "@mdxeditor/editor";
import { useTranslations } from "next-intl";
import type { ContainerDirective } from "mdast-util-directive";
import {
  INTERACTIVE_DIRECTIVE_NAME,
  isInteractiveDirective,
} from "./interactive-mdast";

// The block itself is not mounted here: it may be large, and what the author
// edits is the fallback. The name is shown as written, valid or not.
function InteractiveEditor({
  mdastNode,
}: DirectiveEditorProps<ContainerDirective>) {
  const t = useTranslations("articles.interactiveEditor");
  const name = mdastNode.attributes?.name ?? "";

  return (
    <div
      className="my-6 rounded-lg border border-dashed border-border bg-muted/40 px-4 pb-1 pt-3"
      data-testid="interactive-placeholder"
    >
      <p
        contentEditable={false}
        className="m-0 text-xs font-medium uppercase tracking-wide text-muted-foreground"
      >
        {t("label", { name })}
      </p>
      <NestedLexicalEditor<ContainerDirective>
        block
        getContent={(node) => node.children}
        getUpdatedMdastNode={(node, children) => ({
          ...node,
          children: children as ContainerDirective["children"],
        })}
      />
    </div>
  );
}

export const interactiveDirectiveDescriptor: DirectiveDescriptor<ContainerDirective> =
  {
    name: INTERACTIVE_DIRECTIVE_NAME,
    type: "containerDirective",
    // Empty, so MDXEditor offers no attribute editor. The editor only has to
    // carry the block through a save; `name` rides along on the mdast node.
    attributes: [],
    hasChildren: true,
    testNode: (node) => isInteractiveDirective(node),
    Editor: InteractiveEditor,
  };
