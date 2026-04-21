/**
 * Butterfly
 * ramdom cover
 */

'use strict'

const fs = require('fs')
const path = require('path')

const imgTestReg = /\.(png|jpe?g|gif|svg|webp)(\?.*)?$/i

const getFrontMatter = source => {
  if (!source) return ''

  try {
    const sourcePath = path.join(hexo.source_dir, source)
    const raw = fs.readFileSync(sourcePath, 'utf8')
    const matched = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/)
    return matched ? matched[1] : ''
  } catch (err) {
    return ''
  }
}

const hasExplicitFalse = (source, field) => {
  const frontMatter = getFrontMatter(source)
  if (!frontMatter) return false
  const reg = new RegExp(`(^|\\n)${field}:\\s*false(?:\\s|$)`, 'm')
  return reg.test(frontMatter)
}

const getDefaultCover = data => {
  const { cover: { default_cover: defaultCover } } = hexo.theme.config
  if (!defaultCover) return false
  if (!Array.isArray(defaultCover)) return defaultCover
  if (defaultCover.length === 0) return false

  // Keep the default cover stable for each post so the homepage looks curated.
  const seedText = data.source || data.slug || data.path || data.title || ''
  const seed = [...seedText].reduce((total, char, index) => total + char.charCodeAt(0) * (index + 1), 0)
  return defaultCover[seed % defaultCover.length]
}

const applyPostCover = data => {
  let { cover: coverVal, top_img: topImg } = data

  // Add path to top_img and cover if post_asset_folder is enabled
  if (hexo.config.post_asset_folder) {
    if (topImg && topImg.indexOf('/') === -1 && imgTestReg.test(topImg)) data.top_img = `${data.path}${topImg}`
    if (coverVal && coverVal.indexOf('/') === -1 && imgTestReg.test(coverVal)) data.cover = `${data.path}${coverVal}`
  }

  if (coverVal === false) {
    if (hasExplicitFalse(data.source, 'cover')) return data
    data.cover = null
    coverVal = null
  }

  // If cover is not set, use random cover
  if (!coverVal) {
    const defaultCover = getDefaultCover(data)
    data.cover = defaultCover
    coverVal = defaultCover
  }

  if (coverVal && (coverVal.indexOf('//') !== -1 || imgTestReg.test(coverVal))) {
    data.cover_type = 'img'
  }

  return data
}

hexo.extend.filter.register('before_post_render', applyPostCover)

hexo.extend.filter.register('before_generate', () => {
  const posts = hexo.locals.get('posts')
  if (!posts || typeof posts.forEach !== 'function') return
  posts.forEach(post => applyPostCover(post))
})
