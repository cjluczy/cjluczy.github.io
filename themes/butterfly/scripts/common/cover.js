'use strict'

const fs = require('fs')
const path = require('path')

const imgTestReg = /\.(png|jpe?g|gif|svg|webp)(\?.*)?$/i
const frontMatterCache = new Map()

const getFrontMatter = (hexo, source) => {
  if (!source) return ''
  if (frontMatterCache.has(source)) return frontMatterCache.get(source)

  let frontMatter = ''

  try {
    const sourcePath = path.join(hexo.source_dir, source)
    const raw = fs.readFileSync(sourcePath, 'utf8')
    const matched = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/)
    frontMatter = matched ? matched[1] : ''
  } catch (err) {
    frontMatter = ''
  }

  frontMatterCache.set(source, frontMatter)
  return frontMatter
}

const hasExplicitFalse = (hexo, source, field) => {
  const frontMatter = getFrontMatter(hexo, source)
  if (!frontMatter) return false
  const reg = new RegExp(`(^|\\n)${field}:\\s*false(?:\\s|$)`, 'm')
  return reg.test(frontMatter)
}

const getDefaultCover = (hexo, post) => {
  const { cover: { default_cover: defaultCover } } = hexo.theme.config
  if (!defaultCover) return false
  if (!Array.isArray(defaultCover)) return defaultCover
  if (defaultCover.length === 0) return false

  const seedText = post.source || post.slug || post.path || post.title || ''
  const seed = [...seedText].reduce((total, char, index) => total + char.charCodeAt(0) * (index + 1), 0)
  return defaultCover[seed % defaultCover.length]
}

const resolvePostCover = (hexo, post) => {
  if (!post) return false
  if (post.cover === false && hasExplicitFalse(hexo, post.source, 'cover')) return false
  if (post.cover) return post.cover
  return getDefaultCover(hexo, post)
}

const resolvePostCoverType = (hexo, post) => {
  const cover = resolvePostCover(hexo, post)
  if (!cover) return null
  if (post && post.cover_type) return post.cover_type
  if (cover.indexOf('//') !== -1 || imgTestReg.test(cover)) return 'img'
  return null
}

module.exports = {
  resolvePostCover,
  resolvePostCoverType
}
