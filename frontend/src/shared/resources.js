export const modelImage = (id, part = "portrait") => `/admin/api/resources/model/${id}/${part}`;
export const specialIcon = (index, attribute = 0) => `/admin/api/special-types/${index}/icon?attribute=${attribute}`;
