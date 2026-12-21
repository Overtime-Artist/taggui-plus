from typing import Optional
import operator
from fnmatch import fnmatchcase

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt
from transformers import PreTrainedTokenizerBase

from models.image_list_model import ImageListModel
from utils.image import Image, build_caption_text
from utils.tag_filter import UNCATEGORIZED_VALUES
from utils.token_count import cache_token_counts, count_tokens

COMPARISON_OPERATORS = {
    '=': operator.eq,
    '==': operator.eq,
    '!=': operator.ne,
    '<': operator.lt,
    '>': operator.gt,
    '<=': operator.le,
    '>=': operator.ge
}
WILDCARD_CHARACTERS = frozenset('*?[')


class _ImageFilterValues:
    """The texts of one image that filter terms match against, each built at
    most once however many terms the filter has."""

    def __init__(self, image: Image, tag_separator: str):
        self.image = image
        self.tag_separator = tag_separator
        self._caption = None
        self._casefolded_caption = None
        self._casefolded_tags = None

    @property
    def caption(self) -> str:
        if self._caption is None:
            self._caption = build_caption_text(
                self.image.tags, self.image.natural_language_prompt,
                self.tag_separator)
        return self._caption

    @property
    def casefolded_caption(self) -> str:
        if self._casefolded_caption is None:
            self._casefolded_caption = self.caption.casefold()
        return self._casefolded_caption

    @property
    def casefolded_tags(self) -> set[str]:
        if self._casefolded_tags is None:
            self._casefolded_tags = {tag.casefold()
                                     for tag in self.image.tags}
        return self._casefolded_tags


def filter_uses_key(filter_: list | str | None, key: str) -> bool:
    """Whether the parsed filter contains a `key:` term."""
    if not isinstance(filter_, list):
        return False
    if filter_ and filter_[0] == key:
        return True
    return any(filter_uses_key(element, key) for element in filter_)


class ProxyImageListModel(QSortFilterProxyModel):
    def __init__(self, image_list_model: ImageListModel,
                 tokenizer: Optional[PreTrainedTokenizerBase], tag_separator: str,
                 tag_library_model=None):
        super().__init__()
        # Connected before `setSourceModel` so they run before the proxy
        # re-filters the changed rows.
        image_list_model.dataChanged.connect(self._cache_changed_token_counts)
        image_list_model.modelReset.connect(self._cache_all_token_counts)
        self.setSourceModel(image_list_model)
        self.tokenizer = tokenizer
        self.tag_separator = tag_separator
        self.tag_library_model = tag_library_model
        self.filter: list | None = None

    def set_tokenizer(self, tokenizer: PreTrainedTokenizerBase):
        self.tokenizer = tokenizer
        if self.filter is not None:
            self.invalidateFilter()

    def invalidateFilter(self):
        self._cache_all_token_counts()
        super().invalidateFilter()

    def _cache_token_counts(self, images):
        if self.tokenizer is None or not filter_uses_key(self.filter,
                                                         'tokens'):
            return
        cache_token_counts(self.tokenizer, (
            build_caption_text(image.tags, image.natural_language_prompt,
                               self.tag_separator)
            for image in images))

    def _cache_all_token_counts(self):
        self._cache_token_counts(self.sourceModel().images)

    def _cache_changed_token_counts(self, top_left: QModelIndex,
                                    bottom_right: QModelIndex, *_):
        images = self.sourceModel().images
        self._cache_token_counts(
            images[max(top_left.row(), 0):bottom_right.row() + 1])

    def does_image_match_filter(self, image: Image,
                                filter_: list | str) -> bool:
        """Text matching ignores capitals, like the All Tags and Tag Library
        filters."""
        return self._matches(_ImageFilterValues(image, self.tag_separator),
                             filter_)

    def _matches(self, values: _ImageFilterValues,
                 filter_: list | str) -> bool:
        image = values.image
        if isinstance(filter_, str):
            pattern = f'*{filter_.casefold()}*'
            return (fnmatchcase(values.casefolded_caption, pattern)
                    or fnmatchcase(str(image.path).casefold(), pattern))
        if len(filter_) == 1:
            return self._matches(values, filter_[0])
        if len(filter_) == 2:
            if filter_[0] == 'NOT':
                return not self._matches(values, filter_[1])
            value = filter_[1].casefold()
            if filter_[0] == 'tag':
                if WILDCARD_CHARACTERS.isdisjoint(value):
                    return value in values.casefolded_tags
                return any(fnmatchcase(tag, value)
                           for tag in values.casefolded_tags)
            if filter_[0] == 'caption':
                return fnmatchcase(values.casefolded_caption, f'*{value}*')
            if filter_[0] == 'name':
                return fnmatchcase(image.path.name.casefold(), f'*{value}*')
            if filter_[0] == 'path':
                return fnmatchcase(str(image.path).casefold(), f'*{value}*')
            if filter_[0] == 'nl':
                if value == 'true':
                    return bool(image.natural_language_prompt)
                if value == 'false':
                    return not image.natural_language_prompt
                return fnmatchcase(image.natural_language_prompt.casefold(),
                                   f'*{value}*')
            if filter_[0] == 'complete':
                if value == 'true':
                    return bool(image.is_complete)
                if value == 'false':
                    return not image.is_complete
                return False
            if filter_[0] == 'category':
                if self.tag_library_model is None:
                    return True
                # Same rules as the All Tags filter: `none`/`uncategorized`
                # find tags without a category, other values match part of
                # the category name.
                category_by_tag = self.tag_library_model.category_by_tag
                categories = self.tag_library_model.categories
                if value in UNCATEGORIZED_VALUES:
                    category_ids = {category['id'] for category in categories}
                    return any(category_by_tag.get(tag) not in category_ids
                               for tag in image.tags)
                pattern = f'*{value}*'
                matching_category_ids = {
                    category['id'] for category in categories
                    if fnmatchcase(category['name'].casefold(), pattern)}
                return any(category_by_tag.get(tag) in matching_category_ids
                           for tag in image.tags)
        if filter_[1] == 'AND':
            return (self._matches(values, filter_[0])
                    and self._matches(values, filter_[2:]))
        if filter_[1] == 'OR':
            return (self._matches(values, filter_[0])
                    or self._matches(values, filter_[2:]))
        comparison_operator = COMPARISON_OPERATORS[filter_[1]]
        number_to_compare = None
        if filter_[0] == 'tags':
            number_to_compare = len(image.tags)
        elif filter_[0] == 'chars':
            number_to_compare = len(values.casefolded_caption)
        elif filter_[0] == 'tokens':
            if self.tokenizer is None:
                return True
            # The same count as the Image Tags pane shows.
            number_to_compare = count_tokens(self.tokenizer, values.caption)
        return comparison_operator(number_to_compare, int(filter_[2]))

    def filterAcceptsRow(self, source_row: int,
                         source_parent: QModelIndex) -> bool:
        # Show all images if there is no filter.
        if self.filter is None:
            return True
        image_index = self.sourceModel().index(source_row, 0)
        image: Image = self.sourceModel().data(image_index,
                                               Qt.ItemDataRole.UserRole)
        return self.does_image_match_filter(image, self.filter)

    def is_image_in_filtered_images(self, image: Image) -> bool:
        return (self.filter is None
                or self.does_image_match_filter(image, self.filter))
