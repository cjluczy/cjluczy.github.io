'use strict'

const { resolvePostCover, resolvePostCoverType } = require('../common/cover')

hexo.extend.helper.register('get_post_cover', post => resolvePostCover(hexo, post))
hexo.extend.helper.register('get_post_cover_type', post => resolvePostCoverType(hexo, post))
