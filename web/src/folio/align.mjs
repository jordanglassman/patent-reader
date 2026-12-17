import {mapGrant} from './mapping.mjs';
self.onmessage=({data})=>{try{self.postMessage(mapGrant(data.pages,data.text));}catch(err){self.postMessage({error:err.message});}};
