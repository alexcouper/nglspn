import ReactMarkdown from "react-markdown";
import rehypePrismPlus from "rehype-prism-plus";
import rehypeRaw from "rehype-raw";
import rehypeSanitize from "rehype-sanitize";
import remarkDirective from "remark-directive";
import remarkGfm from "remark-gfm";
import { ArticleGallery } from "./ArticleGallery";
import { ArticleInteractive } from "./ArticleInteractive";
import { galleryImagesFromElement } from "./gallery-hast";
import { interactiveNameFromElement } from "./interactive-hast";
import { remarkGallery } from "./remark-gallery";
import { articleSanitizeSchema } from "./sanitize-schema";

/** Article markdown as the read view renders it, prose styles included. */
export function ArticleMarkdown({ children }: { children: string }) {
  return (
    <div className="markdown markdown-article">
      <ReactMarkdown
        // remarkDirective parses `:::gallery` and `:::interactive`;
        // remarkGallery must follow it, because it is what turns those
        // nodes into something renderable — and what puts every
        // directive it does not recognise back as the literal text the
        // author typed.
        remarkPlugins={[remarkGfm, remarkDirective, remarkGallery]}
        // Plugin order matters: rehypeRaw first to turn HTML strings into
        // hast nodes; rehypePrismPlus second so it can syntax-highlight
        // fenced code blocks into <span class="token …"> tokens;
        // rehypeSanitize last to strip anything outside the allowlist
        // (which now permits className on pre/code/span so Prism's
        // output survives).
        rehypePlugins={[
          rehypeRaw,
          [rehypePrismPlus, { ignoreMissing: true }],
          [rehypeSanitize, articleSanitizeSchema],
        ]}
        components={{
          div: ({ node, children, ...props }) => {
            const images = galleryImagesFromElement(node);
            if (images) return <ArticleGallery images={images} />;
            const interactive = interactiveNameFromElement(node);
            if (interactive) {
              return (
                <ArticleInteractive name={interactive}>
                  {children}
                </ArticleInteractive>
              );
            }
            return <div {...props}>{children}</div>;
          },
          table: ({ children }) => (
            <div className="my-6 overflow-x-auto">
              <table className="w-full text-sm border border-border rounded-lg overflow-hidden border-collapse">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-muted">{children}</thead>
          ),
          tr: ({ children }) => (
            <tr className="border-b border-border last:border-b-0">
              {children}
            </tr>
          ),
          th: ({ children }) => (
            <th className="px-3.5 py-2.5 text-left font-semibold text-foreground align-top">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-3.5 py-2.5 text-left align-top">{children}</td>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
