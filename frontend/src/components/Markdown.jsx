import { Children, isValidElement, memo, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import "katex/dist/katex.min.css";
import { prepareMarkdown } from "../lib/markdown.js";
import Icon from "./Icon.jsx";

const REMARK = [remarkGfm, remarkMath];
const REHYPE = [
  [rehypeKatex, { throwOnError: false, strict: "ignore" }],
  [rehypeHighlight, { detect: false, ignoreMissing: true }],
];

function nodeText(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join("");
  if (isValidElement(node)) return nodeText(node.props.children);
  return "";
}

function CodeBlock({ children }) {
  const codeEl = Children.toArray(children).find(isValidElement);
  const className = codeEl?.props?.className || "";
  const lang = /language-([\w+#-]+)/.exec(className)?.[1] || "";
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(nodeText(codeEl?.props?.children).replace(/\n$/, ""));
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  return (
    <div className="codeblock">
      <div className="codeblock-bar">
        <span className="codeblock-lang">{lang || "text"}</span>
        <button type="button" className="ghost-btn small" onClick={copy} aria-label="Copy code">
          <Icon name={copied ? "check" : "copy"} size={14} />
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code className={className}>{codeEl?.props?.children}</code>
      </pre>
    </div>
  );
}

function Callout({ children }) {
  const isTip = nodeText(children).trim().toLowerCase().startsWith("exam tip");
  return (
    <blockquote className={`callout${isTip ? " tip" : ""}`}>
      {isTip && <Icon name="bulb" size={16} className="callout-icon" />}
      <div>{children}</div>
    </blockquote>
  );
}

function MarkdownView({ text, streaming = false, sources = [], onCite }) {
  const titles = useMemo(() => Object.fromEntries(sources.map((s) => [s.id, `${s.file}${s.location ? `, ${s.location}` : ""}`])), [sources]);

  const components = useMemo(
    () => ({
      a({ href, children, ...rest }) {
        if (href?.startsWith("#cite-")) {
          const id = href.slice(6);
          return (
            <button type="button" className="cite" title={titles[id] || id} onClick={() => onCite?.(id)} aria-label={`Open source ${id.slice(1)}`}>
              {id.slice(1)}
            </button>
          );
        }
        return (
          <a href={href} target="_blank" rel="noreferrer noopener" {...rest}>
            {children}
          </a>
        );
      },
      strong: ({ children }) => <strong className="term">{children}</strong>,
      pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
      table: ({ children }) => (
        <div className="table-wrap">
          <table>{children}</table>
        </div>
      ),
      blockquote: ({ children }) => <Callout>{children}</Callout>,
    }),
    [onCite, titles],
  );

  const prepared = useMemo(() => prepareMarkdown(text, { streaming }), [text, streaming]);

  return (
    <div className={`md${streaming ? " is-streaming" : ""}`}>
      <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={REHYPE} components={components}>
        {prepared}
      </ReactMarkdown>
    </div>
  );
}

export default memo(MarkdownView);
