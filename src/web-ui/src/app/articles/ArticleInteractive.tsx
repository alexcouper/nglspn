import { Suspense, type ReactNode } from "react";
import { interactiveBlock } from "./interactive/lookup";

interface Props {
  name: string;
  // The block's own markdown, already rendered.
  children: ReactNode;
}

/**
 * Mounts the registered interactive block `name`, full-bleed, with the
 * block's content as its fallback. An unregistered name renders the content
 * in the column like any other markdown.
 *
 * The breakout from the prose column is this wrapper's job (`.article-
 * interactive` in `article-markdown.css`); a block fills whatever width it is
 * given.
 */
export function ArticleInteractive({ name, children }: Props) {
  const Block = interactiveBlock(name)?.component;
  if (!Block) return <>{children}</>;

  return (
    <div className="article-interactive" data-interactive={name}>
      <Suspense fallback={children}>
        <Block fallback={children} />
      </Suspense>
    </div>
  );
}
