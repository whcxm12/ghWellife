export interface Section {title:string;summary:string;progress?:number|null;items:{title:string;status:string;emphasis:string;link_label:string;detail_path:string;frontend?:boolean}[]}
export function pageRoute(path:string){return '/'+path}
