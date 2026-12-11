import UriProperty from '../FormatComponents/UriProperty';
import UriReferenceProperty from '../FormatComponents/UriReferenceProperty/UriReferenceProperty';
import DateProperty from '../FormatComponents/DateProperty';
import DateTimeProperty from '../FormatComponents/DateTimeProperty';
import IntegerProperty from '../TypeComponents/IntegerProperty';
import NestedObjectProperty from '../TypeComponents/NestedObjectProperty/NestedObjectProperty';
import DefaultProperty from '../TypeComponents/DefaultProperty/DefaultProperty';
import UrlProperty from '../FormatComponents/UrlProperty';
import TableProperty from '../FormatComponents/TableProperty/TableProperty';
import { TABLE_FORMAT } from '../FormatComponents/TableProperty/utils';

export const FORMAT_TYPES = {
    URI: 'uri',
    URI_REFERENCE: 'uri-reference',
    DATE: 'date',
    DATE_TIME: 'date-time',
    URL: 'url',
    TABLE: TABLE_FORMAT,
};

export const FORMAT_COMPONENTS = {
    [FORMAT_TYPES.URI]: UriProperty,
    [FORMAT_TYPES.URI_REFERENCE]: UriReferenceProperty,
    [FORMAT_TYPES.DATE]: DateProperty,
    [FORMAT_TYPES.DATE_TIME]: DateTimeProperty,
    [FORMAT_TYPES.URL]: UrlProperty,
    [FORMAT_TYPES.TABLE]: TableProperty,
};

export const TYPE_COMPONENTS = {
    integer: IntegerProperty,
    object: NestedObjectProperty,
};

export const DEFAULT_COMPONENT = DefaultProperty;
