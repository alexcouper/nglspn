"use client";

import {
  BlockTypeSelect,
  BoldItalicUnderlineToggles,
  ConditionalContents,
  CreateLink,
  InsertCodeBlock,
  InsertTable,
  ChangeCodeMirrorLanguage,
  ListsToggle,
  MDXEditor,
  type MDXEditorMethods,
  Separator,
  UndoRedo,
  codeBlockPlugin,
  codeMirrorPlugin,
  directivesPlugin,
  headingsPlugin,
  imagePlugin,
  linkDialogPlugin,
  linkPlugin,
  listsPlugin,
  markdownShortcutPlugin,
  quotePlugin,
  tablePlugin,
  thematicBreakPlugin,
  toolbarPlugin,
} from "@mdxeditor/editor";
import "@mdxeditor/editor/style.css";
import "./article-markdown.css";
import { useRef } from "react";
import { useTranslations } from "next-intl";
import { articleCodeMirrorExtensions } from "./article-codemirror-theme";
import { ArticleImageDialog } from "./ArticleImageDialog";
import {
  galleryDirectiveDescriptor,
  passthroughDirectiveDescriptor,
} from "./GalleryDirectiveDescriptor";
import { interactiveDirectiveDescriptor } from "./InteractiveDirectiveDescriptor";
import { galleryDropPlugin } from "./galleryDropPlugin";
import { ImageUploadStatusBar } from "./ImageUploadStatusBar";
import { InsertImageButton } from "./InsertImageButton";
import { useImageUploadStatus } from "./useImageUploadStatus";

interface Props {
  // Inline images are uploaded against the article, so the page creates the
  // draft before mounting the editor.
  articleId: string;
  initialMarkdown: string;
  onChange: (markdown: string) => void;
}

export function ArticleEditor({
  articleId,
  initialMarkdown,
  onChange,
}: Props) {
  const editorRef = useRef<MDXEditorMethods>(null);
  const t = useTranslations("articles.editor");
  const { status, uploadImage, dismissError } = useImageUploadStatus(articleId);

  return (
    <div className="article-editor rounded-lg border border-border bg-white">
      <ImageUploadStatusBar status={status} onDismissError={dismissError} />
      <MDXEditor
        ref={editorRef}
        markdown={initialMarkdown}
        onChange={onChange}
        contentEditableClassName="markdown markdown-article min-h-[60vh] px-4 py-3 outline-none"
        plugins={[
          headingsPlugin(),
          listsPlugin(),
          quotePlugin(),
          thematicBreakPlugin(),
          linkPlugin(),
          linkDialogPlugin(),
          imagePlugin({
            imageUploadHandler: uploadImage,
            ImageDialog: ArticleImageDialog,
          }),
          tablePlugin(),
          codeBlockPlugin({ defaultCodeBlockLanguage: "ts" }),
          codeMirrorPlugin({
            codeBlockLanguages: {
              "": t("languages.plainText"),
              ts: "TypeScript",
              js: "JavaScript",
              tsx: "TSX",
              jsx: "JSX",
              python: "Python",
              bash: t("languages.shell"),
              css: "CSS",
              html: "HTML",
              json: "JSON",
              md: "Markdown",
              sql: "SQL",
            },
            codeMirrorExtensions: articleCodeMirrorExtensions,
          }),
          // The named descriptors have to precede the catch-all: MDXEditor
          // takes the first descriptor whose `testNode` matches.
          directivesPlugin({
            directiveDescriptors: [
              galleryDirectiveDescriptor,
              interactiveDirectiveDescriptor,
              passthroughDirectiveDescriptor,
            ],
            escapeUnknownTextDirectives: true,
          }),
          galleryDropPlugin({ upload: uploadImage }),
          markdownShortcutPlugin(),
          toolbarPlugin({
            toolbarClassName:
              "border-b border-border bg-muted/40 rounded-t-lg",
            toolbarContents: () => (
              <ConditionalContents
                options={[
                  {
                    when: (editor) => editor?.editorType === "codeblock",
                    contents: () => <ChangeCodeMirrorLanguage />,
                  },
                  {
                    fallback: () => (
                      <>
                        {/* Paragraph / Quote / Heading 1-6. The only route to
                            a blockquote besides typing `> `, and the only
                            heading control the toolbar has. */}
                        <BlockTypeSelect />
                        <Separator />
                        <UndoRedo />
                        <Separator />
                        <BoldItalicUnderlineToggles options={["Bold", "Italic"]} />
                        <Separator />
                        <ListsToggle options={["bullet", "number"]} />
                        <Separator />
                        <CreateLink />
                        <InsertImageButton />
                        <Separator />
                        <InsertTable />
                        <InsertCodeBlock />
                      </>
                    ),
                  },
                ]}
              />
            ),
          }),
        ]}
      />
    </div>
  );
}
