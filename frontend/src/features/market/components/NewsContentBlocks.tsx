import React from 'react'
import type { NewsContentBlock } from '@/types'

interface NewsContentBlocksProps {
  blocks: NewsContentBlock[]
  indent?: boolean
}

const NewsContentBlocks: React.FC<NewsContentBlocksProps> = ({ blocks, indent = false }) => {
  // 按 block_order 排序
  const sortedBlocks = [...blocks].sort((a, b) => a.block_order - b.block_order)

  const renderTextBlock = (block: NewsContentBlock) => {
    if (indent) {
      const paragraphs = (block.content || '')
        .split(/\r?\n+/)
        .map((line) => line.replace(/^[\s\u3000]+/, '').trimEnd())
        .filter((line) => line.length > 0)
      if (!paragraphs.length) return null
      return (
        <div key={block.id} className="news-prose-block">
          {paragraphs.map((paragraph, idx) => (
            <p key={idx} className="news-prose-p">
              {paragraph}
            </p>
          ))}
        </div>
      )
    }
    return (
      <div key={block.id} className="mb-4">
        <p className="text-base text-ink leading-7 whitespace-pre-wrap">{block.content}</p>
      </div>
    )
  }

  const renderQuoteBlock = (block: NewsContentBlock) => (
    <div key={block.id} className="mb-4">
      <blockquote className="border-l-4 border-line-strong pl-4 italic text-sm leading-7 text-ink">{block.content}</blockquote>
    </div>
  )

  const renderImageBlock = (block: NewsContentBlock) => (
    <div key={block.id} className="mb-4">
      {block.image_url && (
        <figure className="text-center">
          <img
            src={block.image_url}
            alt={block.image_alt || '新闻图片'}
            className="max-w-full h-auto rounded-lg mx-auto"
            style={block.image_width ? { width: block.image_width } : {}}
          />
          {block.image_alt && <figcaption className="text-sm text-ink-3 mt-2">{block.image_alt}</figcaption>}
        </figure>
      )}
    </div>
  )

  const renderHeadingBlock = (block: NewsContentBlock) => {
    const HeadingTag = block.heading_level || 'h2'
    const headingClasses = {
      h1: 'text-3xl font-bold text-ink mt-6 mb-4',
      h2: 'text-2xl font-semibold text-ink mt-5 mb-3',
      h3: 'text-xl font-medium text-ink mt-4 mb-2',
      h4: 'text-lg font-medium text-ink mt-3 mb-2',
      h5: 'text-base font-medium text-ink mt-2 mb-1',
      h6: 'text-sm font-medium text-ink-2 mt-2 mb-1',
    }

    return (
      <HeadingTag key={block.id} className={headingClasses[block.heading_level || 'h2']}>
        {block.content}
      </HeadingTag>
    )
  }

  const renderTableBlock = (block: NewsContentBlock) => (
    <div key={block.id} className="mb-4">
      {block.table_caption && (
        <p className="text-sm text-ink-2 mb-2">
          {block.table_caption}
          {block.table_unit && <span className="text-ink-3"> ({block.table_unit})</span>}
        </p>
      )}

      {block.table_headers && block.table_rows && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead>
              <tr>
                {block.table_headers.map((header, index) => (
                  <th
                    key={index}
                    className="bg-surface border border-line px-4 py-2 text-left text-sm font-medium text-ink"
                  >
                    {header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.table_rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="hover:bg-surface/75">
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex} className="border border-line px-4 py-2 text-sm text-ink-2">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )

  const renderBlock = (block: NewsContentBlock) => {
    switch (block.block_type) {
      case 'text':
        return renderTextBlock(block)
      case 'quote':
        return renderQuoteBlock(block)
      case 'image':
        return renderImageBlock(block)
      case 'heading':
        return renderHeadingBlock(block)
      case 'table':
        return renderTableBlock(block)
      default:
        return null
    }
  }

  return <div className="space-y-2">{sortedBlocks.map(renderBlock)}</div>
}

export default NewsContentBlocks
