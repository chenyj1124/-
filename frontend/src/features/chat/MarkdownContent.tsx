import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface MarkdownContentProps {
  content: string;
}

/**
 * 安全的 Markdown 渲染：不启用原始 HTML，链接强制安全 rel，
 * 非法协议（javascript:/data:/file: 等）不渲染为可点击链接。
 */
export default function MarkdownContent({ content }: MarkdownContentProps) {
  return (
    <div className="markdown-content">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={(url) => {
          const trimmed = url.trim();
          if (/^(https?:|mailto:|#)/i.test(trimmed)) return trimmed;
          return "";
        }}
        components={{
          a: ({ href, children, ...props }) => {
            if (!href || href === "") {
              return <span>{children}</span>;
            }
            return (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer nofollow"
                {...props}
              >
                {children}
              </a>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
